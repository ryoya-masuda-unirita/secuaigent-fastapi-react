import { useTranslation } from 'react-i18next';
import { FormInput } from '@/components/shared/form-input';
import { FormTextarea } from '@/components/shared/form-textarea';

interface FolderFieldProps {
  id: string;
  value: string;
  error?: string;
  onValueChange: (value: string) => void;
}

export function TrainingFolderNameField({ id, value, error, onValueChange, testid }: FolderFieldProps & { testid: string }) {
  const { t } = useTranslation();
  return <FormInput id={id} label={t('LEARNING_DATA.FOLDER_NAME_LABEL')} placeholder={t('LEARNING_DATA.FOLDER_NAME_PLACEHOLDER')} value={value} error={error} dataTestid={testid} onValueChange={onValueChange} />;
}

export function TrainingFolderDescriptionField({ id, value, error, onValueChange }: FolderFieldProps) {
  const { t } = useTranslation();
  return <FormTextarea textareaId={id} label={t('LEARNING_DATA.FOLDER_DESC_LABEL')} badgeText={t('COMMON.OPTIONAL')} placeholder={t('LEARNING_DATA.FOLDER_DESC_PLACEHOLDER')} rows={4} areaHeight={144} value={value} error={error} onValueChange={onValueChange} />;
}
