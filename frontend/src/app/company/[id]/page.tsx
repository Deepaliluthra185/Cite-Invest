import CompanyReportClient from "./CompanyReportClient";

export function generateStaticParams() {
  return Array.from({ length: 10 }, (_, i) => ({
    id: `ASSET_${String(i + 1).padStart(2, "0")}`,
  }));
}

export default function CompanyPage() {
  return <CompanyReportClient />;
}
