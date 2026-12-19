import RecipeReviewClient from "../../../components/RecipeReviewClient";

export default async function RecipeDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <RecipeReviewClient recipeId={id} />;
}
