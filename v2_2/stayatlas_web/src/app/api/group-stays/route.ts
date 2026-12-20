import { NextRequest } from "next/server";
import { guarded } from "../../../lib/http";
import { read, transact } from "../../../lib/store";
import { marketRequest } from '../../../lib/vendor/group_market/engine.mjs';
import { quoteGroup, confirmGroup, cancelGroup, selectionSchema } from '../../../lib/commerce';
const handlers={quote:quoteGroup,confirm:confirmGroup,cancel:cancelGroup,normalize:(v:unknown)=>selectionSchema.parse(v)};
function dynamic(id:string, body:unknown=null) {
  const result=marketRequest('stayatlas',id,body,handlers);
  if(result?.marketError)throw Error(result.error);
  return result;
}
export const GET = (req: NextRequest) =>
  guarded(req, (id) => dynamic(id) || ({ group: read(id) }));
export const POST = (req: NextRequest) =>
  guarded(req, async (id) => {const body=await req.json();return dynamic(id,body) || transact(id,body);});
