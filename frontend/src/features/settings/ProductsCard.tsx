import { useState } from "react";
import { api, type ProductInfo } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { DataTable } from "../../components/ui/DataTable";
import { ErrorText } from "../../components/ui/ErrorText";
import { useResource } from "../../components/useResource";
import { productColumns } from "./productColumns";
import { ProductDialog } from "./ProductDialog";

export function ProductsCard() {
  const { data, error, reload } = useResource(api.products);
  // undefined: closed. null: a new product.
  const [editing, setEditing] = useState<ProductInfo | null>();
  const saved = () => {
    setEditing(undefined);
    void reload();
  };
  const add = (
    <Button icon="plus" onClick={() => setEditing(null)}>
      Add product
    </Button>
  );
  return (
    <Card title="Monitored products" aside={add}>
      <ErrorText>{error}</ErrorText>
      <DataTable
        columns={productColumns(setEditing)}
        rows={data ?? []}
        rowKey={(p) => String(p.id)}
        empty={data ? "No products yet." : "Loading…"}
      />
      {editing !== undefined && (
        <ProductDialog
          product={editing}
          onSaved={saved}
          onClose={() => setEditing(undefined)}
        />
      )}
    </Card>
  );
}
