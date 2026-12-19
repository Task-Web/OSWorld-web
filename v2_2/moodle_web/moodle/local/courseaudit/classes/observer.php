<?php
namespace local_courseaudit;
defined('MOODLE_INTERNAL') || die();
require_once(__DIR__.'/deadlines.php');
/** Observe real events; never supplies expected task actions, membership or marks. */
class observer {
 private static $events=[];
 private static function row($event,$table,$id,$fields='*'){
  global $DB;
  if(!$id)return null;
  try{$v=$event->get_record_snapshot($table,$id);if($v)return(array)$v;}catch(\Throwable $e){}
  $v=$DB->get_record($table,['id'=>$id],$fields);return$v?(array)$v:null;
 }
 private static function state($e){
  global$DB;
  $d=$e->get_data();$table=$d['objecttable']??'';$id=(int)($d['objectid']??0);$s=['native_current_exists'=>($table&&$id)?$DB->record_exists($table,['id'=>$id]):null];
  if($table==='forum_posts'){
   $s['post']=self::row($e,'forum_posts',$id);
   $did=(int)($s['post']['discussion']??($d['other']['discussionid']??0));
   $s['discussion']=self::row($e,'forum_discussions',$did);
   $s['discussion_author_email']=$s['discussion']?$DB->get_field('user','email',['id'=>$s['discussion']['userid']]):null;
   $s['post_plain_text']=$s['post']?html_to_text($s['post']['message'],0,false):'';
   $s['post_attachments']=[];
   if($s['post']&&$s['discussion']){
    $cm=get_coursemodule_from_instance('forum',$s['discussion']['forum']);$ctx=\context_module::instance($cm->id);
    foreach(get_file_storage()->get_area_files($ctx->id,'mod_forum','attachment',$id,'id',false)as$f){
     $bytes=$f->get_content();$sha=hash('sha256',$bytes);
     $folder=dirname(__DIR__,5).'/state/extracted-uploads';if(!is_dir($folder))mkdir($folder,0700,true);
     $path=$folder.'/'.$sha.'__'.clean_param($f->get_filename(),PARAM_FILE);if(!file_exists($path))file_put_contents($path,$bytes);
     $s['post_attachments'][]=['id'=>(string)$f->get_id(),'path'=>$path,'filename'=>$f->get_filename(),'sha256'=>$sha,'version_sha'=>$sha,'upload_committed'=>true,'native_message_id'=>'forum-post:'.$id,'visible_to_role'=>true,'released'=>true];
    }
   }
   $s['remaining_posts']=array_values(array_map(fn($p)=>['id'=>(int)$p->id,'parent'=>(int)$p->parent,'userid'=>(int)$p->userid],$DB->get_records('forum_posts',['discussion'=>$did],'id','id,parent,userid')));
  }elseif($table==='forum_discussions'){$s['discussion']=self::row($e,'forum_discussions',$id);$s['remaining_post_ids']=array_keys($DB->get_records('forum_posts',['discussion'=>$id],'id','id'));}
  elseif($table==='groups'){
   $s['group']=self::row($e,'groups',$id);
   $s['members']=array_values($DB->get_records_sql('SELECT u.id,u.username,u.idnumber,gm.timeadded FROM {groups_members} gm JOIN {user} u ON u.id=gm.userid WHERE gm.groupid=? ORDER BY u.id',[$id]));
  }elseif($table==='course'){$s['course']=self::row($e,'course',$id);}
  elseif($table==='user_enrolments'){
   $s['enrolment']=self::row($e,'user_enrolments',$id);$enrolid=$s['enrolment']['enrolid']??0;
   $s['enrol_method']=$enrolid?self::row($e,'enrol',$enrolid):null;if($s['enrol_method'])$s['enrol_method']=array_intersect_key($s['enrol_method'],array_flip(['id','courseid','enrol','status']));
  }elseif($table==='assign'){
   $a=self::row($e,'assign',$id);
   $s['assignment']=$a?array_intersect_key($a,array_flip(['id','course','name','duedate','cutoffdate','allowsubmissionsfromdate','timemodified','markingworkflow','grade'])):null;
   $cm=get_coursemodule_from_instance('assign',$id,$a['course']??0,false);
   $s['course_module']=$cm?['id'=>(int)$cm->id,'idnumber'=>$cm->idnumber,'visible'=>(int)$cm->visible]:null;
   $s['course_shortname']=$a?$DB->get_field('course','shortname',['id'=>$a['course']]):null;
   $uid=(int)($d['relateduserid']??0);
   $s['user_flags']=$uid?($DB->get_record('assign_user_flags',['assignment'=>$id,'userid'=>$uid])?:null):null;
   $s['extensions']=[];
   // Events fire after the write. A genuine before state is the controller baseline
   // or previous immutable event, never an invented snapshot at this callback.
   $s['state_semantics']='post-write native snapshot; before state is controller baseline or previous committed snapshot';
  }elseif($table==='grade_grades'){
   $s['grade']=self::row($e,'grade_grades',$id);
   $s['grade_item']=empty($s['grade']['itemid'])?null:self::row($e,'grade_items',$s['grade']['itemid']);
  }elseif($table==='grade_items'){
   $s['grade_item']=self::row($e,'grade_items',$id);
   $s['grade_rows']=array_values($DB->get_records('grade_grades',['itemid'=>$id],'userid','id,itemid,userid,rawgrade,finalgrade,hidden,overridden,excluded,timemodified'));
  }
  // Preserve effective native user/group overrides at their real mutation
  // instant. Group moves can change a deadline without changing assign flags.
  if($table==='assign_overrides'){
   $override=self::row($e,'assign_overrides',$id);
   $aid=(int)($override['assignid']??($d['other']['assignid']??0));
   $s['override']=$override;$s['assignment']=$aid?deadlines::assignment($aid):null;
  }
  if($table==='assign'){
   $full=deadlines::assignment($id);
   if($full){$s['assignment']=$full;$s['extensions']=$full['extensions'];$s['course_shortname']=$full['course_shortname'];}
  }
  $name=$d['eventname']??'';
  if($table==='assign'||$table==='assign_overrides'||
     in_array($name,['\\core\\event\\group_member_added','\\core\\event\\group_member_removed',
       '\\core\\event\\group_deleted','\\core\\event\\course_module_created',
       '\\core\\event\\course_module_updated','\\core\\event\\course_module_deleted'],true)){
   $courseid=(int)($d['courseid']??0);
   if($courseid)$s['deadline_assignments']=deadlines::course($courseid);
   $s['deadline_course_shortname']=$courseid?$DB->get_field('course','shortname',['id'=>$courseid]):null;
   $s['deadline_snapshot_version']=2;
  }
  return$s;
 }
 public static function capture(\core\event\base $e){
  global$DB,$CFG;
  if(!get_config('local_courseaudit','version'))return;
  $d=$e->get_data();$uuid=hash('sha256',random_bytes(32));
  $payload=['schema'=>'westbridge.native-course-event.v8','source_id'=>'moodle-native-course-observer-v8','site_uuid'=>get_config('local_courseaudit','site_uuid'),'database'=>$CFG->dbname,'event_uuid'=>$uuid,'native_event_data'=>$d,'actor_username'=>$DB->get_field('user','username',['id'=>$d['userid']]),'related_username'=>empty($d['relateduserid'])?null:$DB->get_field('user','username',['id'=>$d['relateduserid']]),'event_snapshot'=>self::state($e),'event_monotonic_ns'=>(int)hrtime(true),'event_boot_id'=>trim(file_get_contents('/proc/sys/kernel/random/boot_id'))];
  $row=(object)['eventuuid'=>$uuid,'eventname'=>$d['eventname'],'courseid'=>(int)($d['courseid']??0),'actorid'=>(int)$d['userid'],'objectid'=>(int)($d['objectid']??0),'snapshot'=>json_encode($payload,JSON_UNESCAPED_SLASHES),'callbackstatus'=>'pending'];
  self::$events[spl_object_id($e)]=$DB->insert_record('local_courseaudit_event',$row);
 }
 public static function committed(\core\event\base $e){
  global$DB;
  $key=spl_object_id($e);if(!isset(self::$events[$key]))return;$id=self::$events[$key];unset(self::$events[$key]);
  $row=$DB->get_record('local_courseaudit_event',['id'=>$id],'*',MUST_EXIST);
  $p=json_decode($row->snapshot,true);$p['native_sequence']=(int)$id;$p['post_commit']=true;$p['committed_snapshot']=self::state($e);$p['committed_monotonic_ns']=(int)hrtime(true);
  $payload=json_encode($p,JSON_UNESCAPED_SLASHES);$DB->update_record('local_courseaudit_event',(object)['id'=>$id,'payload'=>$payload,'callbackstatus'=>'committed']);
  if(!get_config('local_courseaudit','callback_enabled'))return;
  $cmd=json_decode(get_config('local_courseaudit','callback_command_json')?:'[]',true);
  if(!is_array($cmd)||!$cmd){$DB->set_field('local_courseaudit_event','callbackstatus','missing-command',['id'=>$id]);return;}
  $pipes=[];$proc=proc_open($cmd,[0=>['pipe','r'],1=>['pipe','w'],2=>['pipe','w']],$pipes);
  if(!is_resource($proc)){$DB->set_field('local_courseaudit_event','callbackstatus','failed',['id'=>$id]);return;}
  fwrite($pipes[0],$payload);fclose($pipes[0]);stream_set_blocking($pipes[1],false);stream_set_blocking($pipes[2],false);
  $out='';$err='';$deadline=hrtime(true)+4000000000;$timedout=false;
  do{$out.=stream_get_contents($pipes[1]);$err.=stream_get_contents($pipes[2]);$s=proc_get_status($proc);if(!$s['running'])break;if(hrtime(true)>=$deadline){$timedout=true;proc_terminate($proc);break;}usleep(10000);}while(true);
  $out.=stream_get_contents($pipes[1]);$err.=stream_get_contents($pipes[2]);fclose($pipes[1]);fclose($pipes[2]);$close=proc_close($proc);$code=$timedout?124:(!$s['running']?$s['exitcode']:$close);$reply=json_decode($out,true);$ok=$code===0&&is_array($reply)&&!empty($reply['ok']);
  $DB->update_record('local_courseaudit_event',(object)['id'=>$id,'callbackstatus'=>$ok?'delivered':'failed','callbackreply'=>json_encode(['exit_code'=>$code,'response'=>$reply,'stderr'=>substr($err,0,1000)],JSON_UNESCAPED_SLASHES)]);
 }
}
