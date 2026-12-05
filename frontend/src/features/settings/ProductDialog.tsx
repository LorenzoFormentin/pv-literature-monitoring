import { useState } from "react";
import { api, type ProductInfo } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { ErrorText } from "../../components/ui/ErrorText";
import { TextArea, TextField } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { Modal } from "../../components/ui/Modal";
import { useSubmit } from "../../components/useSubmit";
import { splitNames } from "../../lib/settings";
import { DeleteProduct } from "./DeleteProduct";

type Props = {
  product: ProductInfo | null;
  onSaved: () => void;
  onClose: () => void;
};

export function ProductDialog({ product, onSaved, onClose }: Props) {
  const [name, setName] = useState(product?.active_ingredient ?? "");
  const [brands, setBrands] = useState(product?.brand_names.join("\n") ?? "");
  const [synonyms, setSynonyms] = useState(product?.synonyms.join("\n") ?? "");
  const { error, busy, run } = useSubmit();
  const save = async () => {
    const body = {
      active_ingredient: name,
      brand_names: splitNames(brands),
      synonyms: splitNames(synonyms),
    };
    await api.saveProduct(body, product?.id);
    onSaved();
  };
  return (
    <Modal title={product ? "Edit product" : "Add product"} onClose={onClose}>
      <form className={layout.stack} onSubmit={(e) => run(save, e)}>
        <TextField
          label="Active ingredient"
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <TextArea
          label="Brand names (one per line)"
          value={brands}
          onChange={(e) => setBrands(e.target.value)}
        />
        <TextArea
          label="Synonyms (one per line)"
          value={synonyms}
          onChange={(e) => setSynonyms(e.target.value)}
        />
        <ErrorText>{error}</ErrorText>
        <div className={layout.actions}>
          {product && <DeleteProduct id={product.id} onDeleted={onSaved} />}
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={busy}>
            Save
          </Button>
        </div>
      </form>
    </Modal>
  );
}
