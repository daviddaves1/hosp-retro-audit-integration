"""Casos de uso do auditor (RF12–RF16) e do hospital (contestação, resultado)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from hospaudit.audit.glosas import create_glosa
from hospaudit.audit.schemas import (
    AccountDetail,
    ContestationReplyIn,
    FindingDecisionIn,
    FindingOut,
    GlosaOut,
    ItemOut,
    ManualGlosaIn,
    QueueEntry,
)
from hospaudit.audit.workflow import finalize_if_resolved, mark, notify, transition
from hospaudit.domain.enums import (
    AccountStatus,
    AttachmentKind,
    ContestationDecision,
    FindingStatus,
    GlosaOrigin,
    GlosaStatus,
    Milestone,
    Role,
)
from hospaudit.domain.models import (
    Account,
    AccountItem,
    Attachment,
    Contestation,
    Finding,
    Glosa,
    Hospital,
)
from hospaudit.errors import Conflict, DomainError, Forbidden, NotFound
from hospaudit.ingestion.documents import store_attachment
from hospaudit.security import audit_trail
from hospaudit.security.auth import Principal

REVIEWABLE = (AccountStatus.PENDING_REVIEW, AccountStatus.CONTESTED)


# ---------------------------------------------------------------------------------------- auditor
def queue(
    session: Session,
    principal: Principal,
    *,
    status: AccountStatus | None,
    mine: bool,
    limit: int,
    offset: int,
) -> list[QueueEntry]:
    """Fila priorizada: prazo de pagamento mais próximo primeiro, depois maior valor (RF12 / RN08)."""
    open_findings = (
        select(func.count())
        .where(Finding.account_id == Account.id, Finding.status == FindingStatus.OPEN)
        .correlate(Account)
        .scalar_subquery()
    )
    contested = (
        select(func.count())
        .where(Glosa.account_id == Account.id, Glosa.status == GlosaStatus.CONTESTED)
        .correlate(Account)
        .scalar_subquery()
    )
    stmt = (
        select(Account, Hospital.code, open_findings, contested)
        .join(Hospital, Hospital.id == Account.hospital_id)
        .where(Account.status.in_([status] if status else REVIEWABLE))
    )
    if mine:
        stmt = stmt.where(Account.assigned_auditor == principal.actor)
    elif not principal.has(Role.GESTOR):
        stmt = stmt.where(
            (Account.assigned_auditor.is_(None)) | (Account.assigned_auditor == principal.actor)
        )
    stmt = stmt.order_by(Account.payment_deadline.asc().nulls_last(), Account.total_billed.desc())
    rows = session.execute(stmt.limit(limit).offset(offset)).all()
    return [
        QueueEntry(
            account_id=acc.id,
            hospital_code=code,
            external_id=acc.external_id,
            guide_number=acc.guide_number,
            status=acc.status,
            total_billed=acc.total_billed,
            payment_deadline=acc.payment_deadline,
            open_findings=n_open,
            contested_glosas=n_contested,
            assigned_auditor=acc.assigned_auditor,
        )
        for acc, code, n_open, n_contested in rows
    ]


def _load_account(session: Session, account_id: uuid.UUID, *, lock: bool = False) -> Account:
    stmt = select(Account).where(Account.id == account_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    account = session.scalar(stmt)
    if account is None:
        raise NotFound("conta não encontrada")
    return account


def _locked_child[T: (Finding, Glosa)](
    session: Session, model: type[T], obj_id: uuid.UUID, lock_account: Callable[[uuid.UUID], Account]
) -> tuple[T, Account]:
    """Trava a CONTA primeiro e só então lê a ocorrência/glosa, sempre do banco.

    Ler o filho antes da trava deixaria duas requisições concorrentes decidirem sobre o mesmo
    estado (ex.: duas confirmações criando duas glosas).
    """
    account_id = session.scalar(select(model.account_id).where(model.id == obj_id))
    if account_id is None:
        raise NotFound("registro não encontrado")
    account = lock_account(account_id)
    child = session.scalar(select(model).where(model.id == obj_id).execution_options(populate_existing=True))
    if child is None:  # pragma: no cover - apagado entre as duas leituras
        raise NotFound("registro não encontrado")
    return child, account


def _require_assignee(account: Account, principal: Principal) -> None:
    if account.assigned_auditor != principal.actor:
        raise Forbidden("a conta precisa estar atribuída a você (use /claim)")


def load_account_for_reading(session: Session, principal: Principal, account_id: uuid.UUID) -> Account:
    """Conta que o usuário pode ler. RNF05: auditor só vê conta atribuída a ele; gestor vê todas."""
    account = _load_account(session, account_id)
    if not principal.has(Role.GESTOR):
        _require_assignee(account, principal)
    return account


def account_detail(session: Session, principal: Principal, account_id: uuid.UUID) -> AccountDetail:
    account = load_account_for_reading(session, principal, account_id)
    docs = session.scalars(
        select(Attachment).where(Attachment.account_id == account.id).order_by(Attachment.created_at)
    ).all()
    audit_trail.record(
        session, action="ACCOUNT_VIEWED", entity_type="account", entity_id=account.id, principal=principal
    )
    return AccountDetail(
        id=account.id,
        hospital_code=account.hospital.code,
        external_id=account.external_id,
        guide_number=account.guide_number,
        beneficiary_card_last4=account.card_last4,
        contract_code=account.contract.code if account.contract else None,
        authorization_linked=account.authorization_id is not None,
        admission_at=account.admission_at,
        discharge_at=account.discharge_at,
        closed_at=account.closed_at,
        care_type=account.care_type,
        accommodation=account.accommodation,
        main_procedure_code=account.main_procedure_code,
        cid_code=account.cid_code,
        total_billed=account.total_billed,
        fees_outside_total=account.fees_outside_total,
        status=account.status,
        assigned_auditor=account.assigned_auditor,
        payment_deadline=account.payment_deadline,
        items=[ItemOut.model_validate(i) for i in account.items],
        findings=[FindingOut.model_validate(f) for f in account.findings],
        glosas=[GlosaOut.model_validate(g) for g in account.glosas],
        documents=[
            {
                "id": str(d.id),
                "kind": d.kind.value,
                "filename": d.filename,
                "content_type": d.content_type,
                "size_bytes": d.size_bytes,
                "contestation_id": str(d.contestation_id) if d.contestation_id else None,
            }
            for d in docs
        ],
    )


def claim(session: Session, principal: Principal, account_id: uuid.UUID) -> Account:
    account = _load_account(session, account_id, lock=True)
    if account.status not in REVIEWABLE:
        raise Conflict(f"conta em {account.status} não está na fila do auditor")
    if account.assigned_auditor not in (None, principal.actor):
        raise Conflict("conta já atribuída a outro auditor")
    account.assigned_auditor = principal.actor
    mark(session, account, Milestone.REVIEW_STARTED, actor=principal.actor)
    audit_trail.record(
        session, action="ACCOUNT_CLAIMED", entity_type="account", entity_id=account.id, principal=principal
    )
    return account


def release(session: Session, principal: Principal, account_id: uuid.UUID) -> Account:
    account = _load_account(session, account_id, lock=True)
    if not principal.has(Role.GESTOR):
        _require_assignee(account, principal)
    account.assigned_auditor = None
    audit_trail.record(
        session, action="ACCOUNT_RELEASED", entity_type="account", entity_id=account.id, principal=principal
    )
    return account


def decide_finding(
    session: Session, principal: Principal, finding_id: uuid.UUID, body: FindingDecisionIn
) -> Finding:
    finding, account = _locked_child(
        session, Finding, finding_id, lambda aid: _load_account(session, aid, lock=True)
    )
    _require_assignee(account, principal)
    if account.status is not AccountStatus.PENDING_REVIEW:
        raise Conflict("decisões só são aceitas com a conta em revisão")
    if finding.status is not FindingStatus.OPEN:
        raise Conflict("ocorrência já decidida")

    finding.decided_by = principal.actor
    finding.decided_at = datetime.now(UTC)
    finding.decision_note = body.note
    if body.decision == "DISMISS":
        finding.status = FindingStatus.DISMISSED
    else:
        finding.status = FindingStatus.CONFIRMED
        amount = body.amount or finding.suggested_amount
        glosa = create_glosa(
            session,
            account=account,
            item=finding.item,
            amount=amount,
            glosa_type=body.glosa_type or finding.glosa_type,
            reason=f"[{finding.rule_code}] {finding.message} — Auditor: {body.note}",
            origin=GlosaOrigin.AUDITOR_CONFIRMED,
            created_by=principal.actor,
            rule_code=finding.rule_code,
            finding_id=finding.id,
            principal=principal,
        )
        if glosa is None:
            raise Conflict("o item já está glosado integralmente")
    audit_trail.record(
        session,
        action="FINDING_DECIDED",
        entity_type="finding",
        entity_id=finding.id,
        details={"account_id": str(account.id), "decision": body.decision, "source": finding.source.value},
        principal=principal,
    )
    return finding


def manual_glosa(session: Session, principal: Principal, account_id: uuid.UUID, body: ManualGlosaIn) -> Glosa:
    account = _load_account(session, account_id, lock=True)
    _require_assignee(account, principal)
    if account.status is not AccountStatus.PENDING_REVIEW:
        raise Conflict("glosa manual só com a conta em revisão")
    item = None
    if body.item_id is not None:
        item = session.get(AccountItem, body.item_id)
        if item is None or item.account_id != account.id:
            raise NotFound("item não encontrado nesta conta")
    glosa = create_glosa(
        session,
        account=account,
        item=item,
        amount=body.amount,
        glosa_type=body.glosa_type,
        reason=body.reason,
        origin=GlosaOrigin.AUDITOR_MANUAL,
        created_by=principal.actor,
        principal=principal,
    )
    if glosa is None:
        raise Conflict("não há saldo para glosar neste item/conta")
    return glosa


def complete_review(session: Session, principal: Principal, account_id: uuid.UUID) -> Account:
    account = _load_account(session, account_id, lock=True)
    _require_assignee(account, principal)
    if account.status is not AccountStatus.PENDING_REVIEW:
        raise Conflict("a conta não está em revisão")
    if any(f.status is FindingStatus.OPEN for f in account.findings):
        raise Conflict("ainda há ocorrências não decididas")
    mark(session, account, Milestone.REVIEW_DONE, actor=principal.actor)
    if any(g.status is GlosaStatus.NOTIFIED for g in account.glosas):
        transition(session, account, AccountStatus.AWAITING_PROVIDER, principal=principal)
        notify(session, account, "GLOSAS_NOTIFIED")
    else:
        transition(session, account, AccountStatus.FINALIZED, principal=principal)
        mark(session, account, Milestone.FINALIZED, actor=principal.actor)
        notify(session, account, "ACCOUNT_FINALIZED")
    return account


def reply_contestation(
    session: Session, principal: Principal, glosa_id: uuid.UUID, body: ContestationReplyIn
) -> Glosa:
    glosa, account = _locked_child(
        session, Glosa, glosa_id, lambda aid: _load_account(session, aid, lock=True)
    )
    _require_assignee(account, principal)
    if glosa.status is not GlosaStatus.CONTESTED:
        raise Conflict("a glosa não está contestada")
    contestation = glosa.contestations[-1]
    contestation.reply = body.reply
    contestation.decision = body.decision
    contestation.replied_by = principal.actor
    contestation.replied_at = datetime.now(UTC)
    glosa.status = (
        GlosaStatus.MAINTAINED if body.decision is ContestationDecision.MAINTAIN else GlosaStatus.REVERSED
    )
    glosa.resolved_at = datetime.now(UTC)
    audit_trail.record(
        session,
        action="CONTESTATION_REPLIED",
        entity_type="glosa",
        entity_id=glosa.id,
        details={"account_id": str(account.id), "decision": body.decision.value},
        principal=principal,
    )
    notify(session, account, "CONTESTATION_REPLIED")
    finalize_if_resolved(session, account, principal=principal)
    return glosa


# ---------------------------------------------------------------------------------------- hospital
def own_account(
    session: Session, principal: Principal, account_id: uuid.UUID, *, lock: bool = False
) -> Account:
    """Isolamento por prestador: conta de outro hospital responde 404 (não revela existência)."""
    stmt = (
        select(Account)
        .join(Hospital, Hospital.id == Account.hospital_id)
        .where(Account.id == account_id, Hospital.code == principal.hospital_code)
    )
    if lock:
        stmt = stmt.with_for_update(of=Account).execution_options(populate_existing=True)
    account = session.scalar(stmt)
    if account is None:
        raise NotFound("conta não encontrada")
    return account


def _own_glosa(session: Session, principal: Principal, glosa_id: uuid.UUID) -> tuple[Glosa, Account]:
    glosa, account = _locked_child(
        session, Glosa, glosa_id, lambda aid: own_account(session, principal, aid, lock=True)
    )
    if account.status not in (AccountStatus.AWAITING_PROVIDER, AccountStatus.CONTESTED):
        raise Conflict("a conta não está aguardando resposta do prestador")
    if glosa.status is not GlosaStatus.NOTIFIED:
        raise Conflict("a glosa já foi respondida")
    return glosa, account


def accept_glosa(session: Session, principal: Principal, glosa_id: uuid.UUID) -> Glosa:
    glosa, account = _own_glosa(session, principal, glosa_id)
    glosa.status = GlosaStatus.ACCEPTED
    glosa.resolved_at = datetime.now(UTC)
    audit_trail.record(
        session,
        action="GLOSA_ACCEPTED",
        entity_type="glosa",
        entity_id=glosa.id,
        details={"account_id": str(account.id)},
        principal=principal,
    )
    finalize_if_resolved(session, account, principal=principal)
    return glosa


def contest_glosa(
    session: Session,
    principal: Principal,
    glosa_id: uuid.UUID,
    argument: str,
    files: list[tuple[str | None, bytes]],
) -> Glosa:
    argument = argument.strip()
    if not 10 <= len(argument) <= 4000:
        raise DomainError("a argumentação deve ter entre 10 e 4000 caracteres")
    if len(files) > 5:
        raise DomainError("no máximo 5 anexos por contestação")
    glosa, account = _own_glosa(session, principal, glosa_id)
    contestation = Contestation(glosa=glosa, argument=argument, created_by=principal.actor)
    session.add(contestation)
    session.flush()
    for filename, data in files:
        store_attachment(
            session,
            account_id=account.id,
            kind=AttachmentKind.CONTESTATION,
            filename=filename,
            data=data,
            uploaded_by=principal.actor,
            contestation_id=contestation.id,
        )
    glosa.status = GlosaStatus.CONTESTED
    audit_trail.record(
        session,
        action="GLOSA_CONTESTED",
        entity_type="glosa",
        entity_id=glosa.id,
        details={"account_id": str(account.id), "attachments": len(files)},
        principal=principal,
    )
    finalize_if_resolved(session, account, principal=principal)
    return glosa
