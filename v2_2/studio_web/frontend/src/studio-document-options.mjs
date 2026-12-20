export const QUESTION_TYPES = [
 ['short_text','Short Answer'],['long_text','Long Answer'],
 ['choice','Multiple Choice'],['checkbox','Checkboxes'],['date','Date'],
 ['email','Email'],['explanation','Explanation']
];
export function documentStatuses(kind) {
 return kind === 'questionnaire'
  ? ['all','draft','sent','viewed','submitted','cancelled']
  : ['all','draft','sent','viewed','signed','cancelled'];
}
export function changeQuestionType(question, type) {
 if (!QUESTION_TYPES.some(([value]) => value === type)) throw new Error('Unknown question type');
 return {...question, type, required:type==='explanation'?false:!!question.required};
}

export function completedContractField(document, field) {
 return document.completed_fields?.[field.id] ?? document.client_fields?.[field.id]
  ?? document.field_values?.[field.id] ?? field.value ?? 'Awaiting client';
}

export function documentTypeLabel(document) {
 const kind=document.kind||document.document_type||(Array.isArray(document.questions)?'questionnaire':'contract');
 return {quote:'Quote',questionnaire:'Questionnaire',contract:'Contract'}[kind]||'Contract';
}

// Imported agreements retain their signed status without inventing signature records.
export function importedSignedAgreement(document) {
 return document?.legacy === true && document.status === 'signed'
  && typeof document.signed_at === 'string' && Number.isFinite(Date.parse(document.signed_at));
}
