"""Modelo canônico da conta hospitalar recebida (contrato de dados compatível com o TISS — RNF07).

``extra="forbid"`` é proposital: campos não previstos (como nome, CPF ou endereço do paciente)
são rejeitados na entrada, garantindo a minimização de dados (RNF03).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from hospaudit.domain.clock import local_date
from hospaudit.domain.enums import AccountStatus, ClinicalPhase, ItemCategory

Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z.\-]{1,20}$")]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z.\-/ ]{3,40}$")]
CardNumber = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9 .\-]{8,30}$")]
Cid = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z][0-9]{2}(\.?[0-9A-Z]{1,2})?$"),
]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AccountItemIn(StrictModel):
    seq: int = Field(ge=1, le=100_000)
    category: ItemCategory
    code: Code
    description: ShortText
    performed_on: date
    sector: Annotated[str, StringConstraints(max_length=80)] | None = None
    quantity: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=4)]
    unit: Annotated[str, StringConstraints(max_length=10)] | None = None
    unit_price: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
    total: Money
    professional_role: Annotated[str, StringConstraints(max_length=40)] | None = None
    professional_council_id: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z\-/]{1,20}$")] | None = (
        None
    )
    access_route: Literal["U", "M", "D"] | None = Field(
        default=None, description="Via de acesso do honorário: U=única, M=múltipla, D=diferente"
    )
    counts_in_total: bool | None = Field(
        default=None,
        description=(
            "Se o item entra no total geral. Padrão: honorários conveniados não entram (são pagos à parte)."
        ),
    )
    performed_at: AwareDatetime | None = Field(
        default=None,
        description="Data e hora de execução, se o sistema de origem tiver (mesmo dia de performed_on)",
    )
    clinical_phase: ClinicalPhase | None = Field(
        default=None,
        description="Fase da cirurgia. Sem ela, a pré-auditoria infere pelo setor e pela data.",
    )

    @model_validator(mode="after")
    def _performed_at_same_day(self) -> AccountItemIn:
        if self.performed_at is not None and local_date(self.performed_at) != self.performed_on:
            raise ValueError("performed_at deve ser do mesmo dia de performed_on")
        return self

    @property
    def effective_counts_in_total(self) -> bool:
        if self.counts_in_total is not None:
            return self.counts_in_total
        return self.category is not ItemCategory.HONORARIO


class AccountIn(StrictModel):
    external_id: Identifier = Field(description="Número da conta no sistema do hospital")
    guide_number: Identifier = Field(description="Número da guia TISS autorizada")
    beneficiary_card_number: CardNumber = Field(description="Carteirinha; pseudonimizada na entrada")
    patient_ref: Identifier = Field(description="Prontuário/atendimento; pseudonimizado na entrada")
    admission_at: AwareDatetime
    discharge_at: AwareDatetime
    closed_at: AwareDatetime
    care_type: Literal["INTERNACAO", "AMBULATORIAL", "URGENCIA"] = "INTERNACAO"
    accommodation: Annotated[str, StringConstraints(max_length=40)] | None = None
    main_procedure_code: Code
    cid_code: Cid
    declared_total: Money = Field(description="Total geral declarado pelo hospital (sem honorários à parte)")
    items: list[AccountItemIn] = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def _consistency(self) -> AccountIn:
        if self.discharge_at < self.admission_at:
            raise ValueError("discharge_at anterior a admission_at")
        if self.closed_at < self.discharge_at:
            raise ValueError("closed_at anterior à alta")
        seqs = [i.seq for i in self.items]
        if len(seqs) != len(set(seqs)):
            raise ValueError("seq repetido entre os itens")
        return self


class AccountAccepted(BaseModel):
    account_id: uuid.UUID
    status: AccountStatus
    duplicate: bool = False


class AccountRejection(BaseModel):
    account_id: uuid.UUID
    status: AccountStatus
    reasons: list[str]


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime
