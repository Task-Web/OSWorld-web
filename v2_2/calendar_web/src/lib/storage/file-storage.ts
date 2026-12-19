import { createHash, randomUUID } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync, renameSync, unlinkSync } from "node:fs";
import { join } from "node:path";
import type { UserState } from "../types";
import type { StateStorage } from "./types";

/** Optional durable storage for a single application worker. */
export class FileStorage<T extends Record<string, unknown>> implements StateStorage<T> {
  constructor(private directory: string) { mkdirSync(directory, {recursive:true}); }
  private path(userId:string) { return join(this.directory,createHash("sha256").update(userId).digest("hex")+".json"); }
  async get(userId:string):Promise<UserState<T>|undefined> {
    try { return JSON.parse(readFileSync(this.path(userId),"utf8")); }
    catch(error) { if((error as NodeJS.ErrnoException).code==="ENOENT")return undefined;throw error; }
  }
  async set(userId:string,state:UserState<T>):Promise<void> {
    const target=this.path(userId),partial=target+"."+randomUUID();
    writeFileSync(partial,JSON.stringify(state),{mode:0o600});renameSync(partial,target);
  }
  async delete(userId:string):Promise<void> {
    try { unlinkSync(this.path(userId)); }
    catch(error) {if((error as NodeJS.ErrnoException).code!=="ENOENT")throw error;}
  }
  async has(userId:string):Promise<boolean> { return (await this.get(userId))!==undefined; }
}
