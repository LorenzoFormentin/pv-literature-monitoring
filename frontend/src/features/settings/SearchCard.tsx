import { api } from "../../api/client";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import layout from "../../components/ui/Layout.module.css";
import { useResource } from "../../components/useResource";
import { FrequencyForm } from "./FrequencyForm";
import { StartSearch } from "./StartSearch";

export function SearchCard() {
  const { data, error } = useResource(api.searchSettings);
  return (
    <Card title="Search">
      <div className={layout.stack}>
        <ErrorText>{error}</ErrorText>
        {data && <FrequencyForm initial={data.search_frequency_days} />}
        <StartSearch />
      </div>
    </Card>
  );
}
