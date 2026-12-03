import type { components } from './schema'

type Schemas = components['schemas']

export type AccountStatus = Schemas['AccountStatus']
export type FindingStatus = Schemas['FindingStatus']
export type FindingSource = Schemas['FindingSource']
export type Severity = Schemas['Severity']
export type GlosaType = Schemas['GlosaType']
export type GlosaStatus = Schemas['GlosaStatus']
export type GlosaOrigin = Schemas['GlosaOrigin']
export type ItemCategory = Schemas['ItemCategory']
export type ClinicalPhase = Schemas['ClinicalPhase']

export type QueueEntry = Schemas['QueueEntry']
export type AccountDetail = Schemas['AccountDetail']
export type AccountItem = Schemas['ItemOut']
export type Finding = Schemas['FindingOut']
export type Glosa = Schemas['GlosaOut']
export type DocumentInfo = Schemas['DocumentOut']
export type FindingDecisionIn = Schemas['FindingDecisionIn']
export type ManualGlosaIn = Schemas['ManualGlosaIn']
