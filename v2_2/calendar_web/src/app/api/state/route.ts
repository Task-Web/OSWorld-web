import { NextRequest } from "next/server";
import { getUserId, createResponseWithCookie } from "@/lib/cookies";
import { stateStore } from "@/lib/state-store";
export async function GET(request: NextRequest) { const id=await getUserId(request); return createResponseWithCookie({user_id:id,state:await stateStore.getState(id)},id); }
export async function PUT(request: NextRequest) { const id=await getUserId(request),body=await request.json(); return createResponseWithCookie({user_id:id,state:await stateStore.replaceState(id,body)},id); }
export async function PATCH(request: NextRequest) { const id=await getUserId(request),body=await request.json(); return createResponseWithCookie({user_id:id,state:await stateStore.patchState(id,body.data,body.note)},id); }
export async function DELETE(request: NextRequest) { const id=await getUserId(request); return createResponseWithCookie({user_id:id,state:await stateStore.resetState(id)},id); }
