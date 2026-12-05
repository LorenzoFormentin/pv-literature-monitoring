import type { ProductInfo } from "../../api/client";
import { Button } from "../../components/ui/Button";
import type { Column } from "../../components/ui/DataTable";

export function productColumns(
  onEdit: (product: ProductInfo) => void,
): Column<ProductInfo>[] {
  return [
    {
      header: "Active ingredient",
      sort: (p) => p.active_ingredient,
      cell: (p) => <strong>{p.active_ingredient}</strong>,
    },
    { header: "Brand names", cell: (p) => p.brand_names.join(", ") || "—" },
    { header: "Synonyms", cell: (p) => p.synonyms.join(", ") || "—" },
    {
      header: "Actions",
      cell: (p) => (
        <Button
          variant="ghost"
          aria-label={`Edit ${p.active_ingredient}`}
          onClick={() => onEdit(p)}
        >
          Edit
        </Button>
      ),
    },
  ];
}
