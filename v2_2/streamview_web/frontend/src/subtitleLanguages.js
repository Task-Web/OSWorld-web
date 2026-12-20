export const SUBTITLE_LANGUAGES=[['en','English'],['zh-Hans','Chinese (Simplified)'],['zh-Hant','Chinese (Traditional)'],['es','Spanish'],['fr','French'],['de','German'],['ja','Japanese'],['ko','Korean'],['pt','Portuguese'],['it','Italian']];
export const subtitleLanguageName=language=>SUBTITLE_LANGUAGES.find(([code])=>code===language)?.[1]||language;
