import { formatDistance, formatDistanceToNow } from 'date-fns';
import { TEACHER_MODE } from '../teacherMode';

export function formatRelativeTime(timestamp, state) {
  return TEACHER_MODE
    ? formatDistance(new Date(timestamp), new Date(state.scenarioNow || '2026-10-26T08:00:00Z'), { addSuffix: true })
    : formatDistanceToNow(new Date(timestamp), { addSuffix: true });
}
