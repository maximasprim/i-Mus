import { redirect } from "next/navigation";

// A category's own address: shows the same listing as the search page, filtered to that category.
export default async function CategoryPage({ params }: { params: Promise<{ catSlug: string }> }) {
  const { catSlug } = await params;
  redirect(`/search?category=${encodeURIComponent(catSlug)}`);
}
