// Typed product schema (013) shared by the schema manager and the product form.
export type FieldKind = 'text' | 'number' | 'enum' | 'multi' | 'bool';
export type SchemaField = {
  id: number; type_key: string; key: string; label_fa: string; kind: FieldKind; unit: string;
  options: { value: string; label: string }[]; live_options: boolean; group_fa: string; help_fa: string;
  filterable: boolean; comparable: boolean; aliases: string[]; sort_order: number;
};
export type ProductType = {
  key: string; label_fa: string; category_id: number | null; description_fa: string;
  is_key_family: boolean; is_active: boolean; sort_order: number; product_count?: number;
};
export type SchemaFields = SchemaField[] | Record<string, SchemaField[]>;
export type Schema = { types: ProductType[]; fields: SchemaFields; kinds: FieldKind[]; common_key: string; groups?: string[] };

export const KIND_LABEL: Record<FieldKind, string> = {
  text: 'متن', number: 'عدد + واحد', enum: 'انتخابی (یکی)', multi: 'انتخابی (چندتایی)', bool: 'بله/خیر',
};

export function fieldsForType(schema: Schema | null, typeKey: string): SchemaField[] {
  if (!schema) return [];
  const common = schema.common_key || '_common';
  const fields = Array.isArray(schema.fields)
    ? schema.fields
    : Object.entries(schema.fields || {}).flatMap(([key, rows]) =>
      Array.isArray(rows) ? rows.map((field) => ({ ...field, type_key: key })) : []);
  return fields
    .filter((f) => f.type_key === common || (typeKey && f.type_key === typeKey))
    .sort((a, b) => a.sort_order - b.sort_order || (a.type_key === common ? 1 : 0) - (b.type_key === common ? 1 : 0) || a.id - b.id);
}

export function isEmptyValue(v: unknown): boolean {
  if (v == null) return true;
  if (Array.isArray(v)) return !v.some((x) => String(x).trim());
  return String(v).trim() === '';
}
