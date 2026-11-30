import { isSameLocalLearningConnection } from '@/components/features/admin/training-data/local-training-api';
import type { FeedbackLearningFile } from '@/types/training-data.types';
import type { LearningFileKey, PendingOperation } from './feedback-learning-types';

export function cloudCleanupDestination(operation: PendingOperation | null): string | null {
  return operation?.phase === 'verify-add' &&
    operation.cleanupPending &&
    !operation.destinationConnection
    ? operation.destinationIndexId
    : null;
}

export function canDetach(
  operation: PendingOperation | null,
): operation is PendingOperation & { destinationIndexId: string } {
  return (
    !!operation?.destinationIndexId && operation.phase === 'verify-add' && !operation.cleanupPending
  );
}

export function canChooseAgain(operation: PendingOperation | null): boolean {
  return (
    canDetach(operation) ||
    (operation?.phase === 'confirm-delete' && !operation.sentDeletes?.length)
  );
}

export function sameFileSet(left: readonly LearningFileKey[], right: readonly LearningFileKey[]): boolean {
  return (
    left.length === right.length &&
    right.every(
      (other) =>
        left.filter(
          (file) =>
            sameFile(file, other) &&
            (!other.connection ||
              isSameLocalLearningConnection(file.connection, other.connection, 'delete')),
        ).length === 1,
    )
  );
}

export function isActiveLearningFile(file: FeedbackLearningFile): boolean {
  return file.status === undefined || file.status === 'ENABLE';
}

export function sameFile(left: LearningFileKey, right: LearningFileKey): boolean {
  return left.id === right.id && left.indexId === right.indexId;
}
