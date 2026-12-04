import { TextField } from "../../components/ui/Field";

export function ReadOnlyFields({ fields }: { fields: string[][] }) {
  return fields.map(([label, value]) => (
    <TextField key={label} label={label} value={value} readOnly />
  ));
}
