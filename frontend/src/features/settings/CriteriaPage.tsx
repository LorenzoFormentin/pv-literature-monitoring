import { PendingButton } from "../../components/ui/Button";
import layout from "../../components/ui/Layout.module.css";
import { ProductsCard } from "./ProductsCard";
import { SampleCriteria } from "./SampleCriteria";
import { SearchCard } from "./SearchCard";

export function CriteriaPage() {
  return (
    <>
      <div className={layout.actions}>
        <PendingButton icon="git-compare">Compare versions</PendingButton>
        <PendingButton variant="primary">Propose change</PendingButton>
      </div>
      {/* TODO(info-mancante): no Figma screen for products and search; provisional structure. */}
      <ProductsCard />
      <SearchCard />
      <SampleCriteria />
    </>
  );
}
