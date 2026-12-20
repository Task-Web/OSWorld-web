import { test, expect } from "vitest";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { FileStorage } from "./file-storage";
import { createStateStore } from "../state-store";
test("a fresh storage instance retains user edits and deletion",async()=>{
  const dir=mkdtempSync(join(tmpdir(),"calendar-state-"));
  try {
    const first=createStateStore(new FileStorage(dir));
    await first.replaceState("../customer",{data:{events:[{id:"event",title:"Review"}]}});
    const restarted=createStateStore(new FileStorage(dir));
    expect((await restarted.getState("../customer")).data.events).toEqual([{id:"event",title:"Review"}]);
    await restarted.deleteState("../customer");
    expect(await first.hasState("../customer")).toBe(false);
  }finally{rmSync(dir,{recursive:true,force:true});}
});
