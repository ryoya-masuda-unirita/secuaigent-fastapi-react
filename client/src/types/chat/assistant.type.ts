export interface Assistant {
  id: string;
  name: string;
  description: string;
  category: string;
  model: string;
  isDefault?: boolean;
}
