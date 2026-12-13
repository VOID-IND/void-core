import schema from "../../../../../../../packages/app-specification/manifest-v1.schema.json";

export const dynamic = "force-static";
export function GET() { return Response.json(schema); }
