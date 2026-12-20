import {test} from 'node:test';
import assert from 'node:assert/strict';
import {workspaceAppUrl} from '../src/workspaceRouting.js';
import {folioAlbumUrl} from '../src/appRouting.js';

test('suite links use configured public origin and current workspace',()=>{
 const target=new URL(workspaceAppUrl({origin:'https://studio.example.test',configured:'https://folio.example.test/?view=all&cookie=old',identity:'workspace-a'}));
 assert.equal(target.origin,'https://folio.example.test');
 assert.equal(target.searchParams.get('cookie'),'workspace-a');
 assert.equal(target.searchParams.get('view'),'all');
});
test('missing or executable suite destinations are rejected',()=>{
 for(const configured of [null,'javascript:alert(1)','file:///private/data','https://user:pass@example.test'])
  assert.throws(()=>workspaceAppUrl({origin:'https://studio.example.test',configured,identity:'workspace-a'}));
});
test('album deep links retain public hosting and workspace',()=>{
 const target=new URL(folioAlbumUrl('https://studio.example.test/#/albums/a',{workspace_identity:'workspace-b',folio_url:'https://folio.example.test'},'album /1'));
 assert.equal(target.origin,'https://folio.example.test');assert.equal(target.searchParams.get('cookie'),'workspace-b');assert.equal(target.hash,'#/albums/album%20%2F1');
});
