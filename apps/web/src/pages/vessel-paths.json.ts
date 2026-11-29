import { vesselStaticPaths } from "../lib/vessel";

export async function GET() {
  const apiUrl = import.meta.env.API_BASE_URL;
  if (!apiUrl)
    throw new Error("API_BASE_URL is required to build vessel paths");
  const paths = await vesselStaticPaths(apiUrl);
  return new Response(
    JSON.stringify(
      paths.map(({ params, props }) => ({
        id: props.vesselId,
        slug: params.slug,
        area: props.area,
        lang: params.lang,
      })),
    ),
    { headers: { "content-type": "application/json; charset=utf-8" } },
  );
}
