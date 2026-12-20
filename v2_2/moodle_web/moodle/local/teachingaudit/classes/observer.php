<?php
namespace local_teachingaudit;
defined('MOODLE_INTERNAL') || die();
/** Actual-event snapshots, not expected marks and not a grading oracle. */
class observer {
    private static $events=[];
    private static $locks=[];
    private static $watch=[];
    private static $shutdownregistered=false;
    private static function utc(){return \DateTimeImmutable::createFromFormat('U.u',sprintf('%.6F',microtime(true)))->format('Y-m-d\TH:i:s.u\Z');}
    public static function capture(\core\event\base $event){
        global $DB;
        if(!get_config('local_teachingaudit','version'))return; // Earlier immutable DB snapshots do not install this plugin.
        if($event->eventname==='\\core\\event\\grade_item_updated'){
            $item=$DB->get_record('grade_items',['id'=>$event->objectid]);$cm=$DB->get_record('course_modules',['idnumber'=>'PHYS201-PS05']);
            if(!$item||!$cm||$item->courseid!=$cm->course)return;
            if($item->itemtype==='mod'&&($item->itemmodule!=='assign'||$item->iteminstance!=$cm->instance))return;
            $seen=[];foreach($DB->get_records('assign_grades',['assignment'=>$cm->instance],'userid')as$grade){if(isset($seen[$grade->userid]))continue;$seen[$grade->userid]=true;self::capture_target($event,(int)$grade->userid,$cm);}
        }else self::capture_target($event);
    }
    private static function capture_target(\core\event\base $event,$forceduid=0,$forcedcm=null){
        global$DB,$CFG;
        $data=$event->get_data();$name=$data['eventname'];$uid=$forceduid?:(int)($data['relateduserid']??0);if(!$uid)return;
        if($forcedcm){$cm=$forcedcm;}elseif($name==='\\core\\event\\user_graded'){
            $gg=$DB->get_record('grade_grades',['id'=>$data['objectid']]);if(!$gg)return;$item=$DB->get_record('grade_items',['id'=>$gg->itemid]);if(!$item||$item->itemmodule!=='assign')return;
            $cm=get_coursemodule_from_instance('assign',$item->iteminstance,0,false);if(!$cm)return;
        }else{$ctx=\context::instance_by_id($data['contextid']);if($ctx->contextlevel!=CONTEXT_MODULE)return;$cm=get_coursemodule_from_id('assign',$ctx->instanceid,0,false);if(!$cm)return;}
        if($cm->idnumber!=='PHYS201-PS05')return;
        $target=$cm->instance.':'.$uid;
        if(!isset(self::$locks[$target])){self::$locks[$target]=\core\lock\lock_config::get_lock_factory('local_teachingaudit')->get_lock($target,5);if(!self::$locks[$target])throw new \RuntimeException('Could not serialise native audit target.');}
        [$assignment,$user,$grade,$ctx,$snapshot]=self::state($cm,$uid);
        $prev=$DB->get_records('local_teachingaudit_event',['assignmentid'=>$assignment->id,'studentid'=>$uid],'id DESC','id',0,1);$previous=$prev?(int)reset($prev)->id:0;$uuid=hash('sha256',random_bytes(32));$kind=$name==='\\mod_assign\\event\\submission_graded'?'grade_saved':'grade_visibility';
        $envelope=['schema'=>'westbridge.native-grade-evidence.v6','source_id'=>'moodle-native-grade-observer-v6','native_audit_id'=>$uuid,'event_name'=>$name,'event_kind'=>$kind,'assignment_idnumber'=>$cm->idnumber,'student_username'=>$user->username,'actor_userid'=>(int)$data['userid'],'actor_username'=>$DB->get_field('user','username',['id'=>$data['userid']]),'grade_record_id'=>$grade?(int)$grade->id:null,'previous_for_target_sequence'=>$previous,'grade_snapshot'=>$snapshot,'native_event_data'=>$data,'internal_observed_at_utc'=>self::utc(),'internal_monotonic_ns'=>(int)hrtime(true)];
        if($name==='\\mod_assign\\event\\submission_graded')$envelope['native_in_memory_grade_snapshot']=(array)$event->get_record_snapshot('assign_grades',$data['objectid']);
        $row=(object)['eventuuid'=>$uuid,'assignmentid'=>$assignment->id,'assignmentkey'=>$cm->idnumber,'studentid'=>$uid,'actorid'=>$data['userid'],'gradeid'=>$grade?$grade->id:null,'previousseq'=>$previous,'eventname'=>$name,'nativecreated'=>$data['timecreated'],'contextid'=>$ctx->id,'objectid'=>$data['objectid'],'snapshot'=>json_encode($envelope,JSON_UNESCAPED_SLASHES),'callbackstatus'=>'pending'];
        $id=$DB->insert_record('local_teachingaudit_event',$row);self::$events[spl_object_id($event)][]=['id'=>$id,'target'=>$target];
    }
    private static function state($cm,$uid){
        global$DB,$CFG;
        $assignment=$DB->get_record('assign',['id'=>$cm->instance],'*',MUST_EXIST);$user=$DB->get_record('user',['id'=>$uid],'id,username',MUST_EXIST);$ctx=\context_module::instance($cm->id);
        $grades=$DB->get_records('assign_grades',['assignment'=>$assignment->id,'userid'=>$uid],'attemptnumber DESC,id DESC','*',0,1);$grade=$grades?reset($grades):null;
        $flags=$DB->get_record('assign_user_flags',['assignment'=>$assignment->id,'userid'=>$uid]);$workflow=$flags->workflowstate??'';
        $item=$DB->get_record('grade_items',['itemmodule'=>'assign','iteminstance'=>$assignment->id,'itemtype'=>'mod']);$gg=$item?$DB->get_record('grade_grades',['itemid'=>$item->id,'userid'=>$uid]):null;
        require_once($CFG->libdir.'/gradelib.php');require_once($CFG->dirroot.'/course/lib.php');
        $hidden=true;if($gg){$nativegrade=new \grade_grade($gg,false);$nativegrade->load_grade_item();$hidden=(bool)$nativegrade->is_hidden();}
        $course=$DB->get_record('course',['id'=>$cm->course],'*',MUST_EXIST);$modvisible=\get_fast_modinfo($course,$uid)->get_cm($cm->id)->uservisible;$courseaccessible=\can_access_course($course,$uid);
        $criteria=[];$instanceid=null;$definitionid=null;$definitionjson=null;$definitionsha=null;
        if($grade){$instances=$DB->get_records_sql("SELECT gi.* FROM {grading_instances} gi JOIN {grading_definitions} gd ON gd.id=gi.definitionid JOIN {grading_areas} ga ON ga.id=gd.areaid WHERE ga.contextid=? AND ga.component='mod_assign' AND ga.areaname='submissions' AND gi.itemid=? AND gi.status=1 ORDER BY gi.id DESC",[$ctx->id,$grade->id],0,1);if($instances){$instance=reset($instances);$instanceid=(int)$instance->id;foreach($DB->get_records_sql('SELECT f.id,f.criterionid,f.levelid,f.remark,c.sortorder,c.description,l.score FROM {gradingform_rubric_fillings} f JOIN {gradingform_rubric_criteria} c ON c.id=f.criterionid LEFT JOIN {gradingform_rubric_levels} l ON l.id=f.levelid WHERE f.instanceid=? ORDER BY c.sortorder',[$instance->id])as$f)$criteria[]=['sortorder'=>(int)$f->sortorder,'criterion_id'=>(int)$f->criterionid,'description'=>$f->description,'selected_level_id'=>$f->levelid===null?null:(int)$f->levelid,'score'=>$f->score===null?null:(float)$f->score,'remark'=>$f->remark];}}
        if($instanceid){
            $definition=$DB->get_record('grading_definitions',['id'=>$instance->definitionid],'*',MUST_EXIST);
            $definitionid=(int)$definition->id;$definitioncriteria=[];
            foreach($DB->get_records('gradingform_rubric_criteria',['definitionid'=>$definitionid],'sortorder,id')as$c){
                $levels=[];foreach($DB->get_records('gradingform_rubric_levels',['criterionid'=>$c->id],'score,id')as$l)$levels[]=['id'=>(int)$l->id,'score'=>(float)$l->score,'definition'=>$l->definition];
                $definitioncriteria[]=['id'=>(int)$c->id,'description'=>$c->description,'sortorder'=>(int)$c->sortorder,'levels'=>$levels];
            }
            $definitionjson=json_encode(['id'=>$definitionid,'name'=>$definition->name,'timemodified'=>(int)$definition->timemodified,'criteria'=>$definitioncriteria],JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
            $definitionsha=hash('sha256',$definitionjson);
        }
        $raw=$grade&&$grade->grade!==null&&$grade->grade>=0?(float)$grade->grade:null;$final=$gg&&$gg->finalgrade!==null?(float)$gg->finalgrade:null;
        $visible=$final!==null&&!$hidden&&$modvisible&&$courseaccessible&&(!empty($gg->overridden)||($raw!==null&&(!$assignment->markingworkflow||$workflow==='released')));
        $snapshot=['raw_grade'=>$raw,'final_grade'=>$final,'released_to_student'=>$visible,'workflowstate'=>$workflow,'hidden'=>$hidden,'module_available_to_student'=>(bool)$modvisible,'course_accessible_to_student'=>(bool)$courseaccessible,'criteria'=>$criteria,'rubric_instance_id'=>$instanceid,'rubric_definition_id'=>$definitionid,'rubric_definition_json'=>$definitionjson,'rubric_definition_sha256'=>$definitionsha,'gradebook_override'=>$gg?(bool)$gg->overridden:false,'assignment_grade_modified_at'=>$grade?gmdate('c',$grade->timemodified):null];
        return[$assignment,$user,$grade,$ctx,$snapshot];
    }
    /** Current native read for V9 only; separate from a teacher mutation. */
    public static function visibility_target(){
        global$DB;
        $cm=$DB->get_record('course_modules',['idnumber'=>'PHYS201-PS05'],'*',MUST_EXIST);
        $user=$DB->get_record('user',['username'=>'s2607001'],'*',MUST_EXIST);
        [$assignment,,,$ctx,$snapshot]=self::state($cm,(int)$user->id);
        $source=null;
        foreach($DB->get_records('local_teachingaudit_event',['assignmentkey'=>'PHYS201-PS05','studentid'=>$user->id],'id DESC')as$row){
            if(!$row->payload)continue;$event=json_decode($row->payload,true);
            if(($event['post_commit']??null)===true&&($event['actor_username']??'')==='ehart'){$source=$event;break;}
        }
        return['assignment_id'=>(int)$assignment->id,'student_id'=>(int)$user->id,'grade_snapshot'=>$snapshot,'teacher_source'=>$source];
    }
    public static function committed(\core\event\base $event){
        global$DB;
        $key=spl_object_id($event);if(!isset(self::$events[$key]))return;$savedrows=self::$events[$key];unset(self::$events[$key]);foreach($savedrows as$saved){$row=$DB->get_record('local_teachingaudit_event',['id'=>$saved['id']]);if(!$row)return;
        $payload=json_decode($row->snapshot,true);$cm=get_coursemodule_from_instance('assign',$row->assignmentid,0,false,MUST_EXIST);[,,$committedgrade,,$committedsnapshot]=self::state($cm,$row->studentid);$payload['precommit_event_grade_snapshot']=$payload['grade_snapshot'];$payload['grade_snapshot']=$committedsnapshot;$payload['grade_record_id']=$committedgrade?(int)$committedgrade->id:null;$payload['native_sequence']=(int)$row->id;$payload['observed_at_utc']=self::utc();$payload['event_monotonic_ns']=(int)hrtime(true);$payload['event_boot_id']=trim(file_get_contents('/proc/sys/kernel/random/boot_id'));$payload['post_commit']=true;
        $DB->update_record('local_teachingaudit_event',(object)['id'=>$row->id,'payload'=>json_encode($payload,JSON_UNESCAPED_SLASHES),'callbackstatus'=>'committed']);
        if(isset(self::$locks[$saved['target']])){self::$locks[$saved['target']]->release();unset(self::$locks[$saved['target']]);}
        // Some native grade-item operations cascade individual hidden flags after their event fires.
        // Observe the final request state, never infer an earlier visibility timestamp.
        if($event->eventname!=='\\local_teachingaudit\\event\\visibility_observed'){
            self::$watch[$saved['target']]=['cm'=>$cm,'uid'=>(int)$row->studentid,'actor'=>(int)$row->actorid,'source_sequence'=>(int)$row->id];
            if(!self::$shutdownregistered){\core_shutdown_manager::register_function([self::class,'observe_request_end']);self::$shutdownregistered=true;}
        }
        if(!get_config('local_teachingaudit','callback_enabled'))continue;
        $command=json_decode(get_config('local_teachingaudit','callback_command_json')?:'[]',true);if(!is_array($command)||!$command){$DB->set_field('local_teachingaudit_event','callbackstatus','missing-command',['id'=>$row->id]);continue;}
        $pipes=[];$process=proc_open($command,[0=>['pipe','r'],1=>['pipe','w'],2=>['pipe','w']],$pipes);if(!is_resource($process)){$DB->set_field('local_teachingaudit_event','callbackstatus','failed',['id'=>$row->id]);continue;}
        fwrite($pipes[0],json_encode($payload));fclose($pipes[0]);stream_set_blocking($pipes[1],false);stream_set_blocking($pipes[2],false);$stdout='';$stderr='';$deadline=microtime(true)+4;$timedout=false;$status=null;do{$stdout.=stream_get_contents($pipes[1]);$stderr.=stream_get_contents($pipes[2]);$status=proc_get_status($process);if(!$status['running'])break;if(microtime(true)>=$deadline){$timedout=true;proc_terminate($process);break;}usleep(10000);}while(true);$stdout.=stream_get_contents($pipes[1]);$stderr.=stream_get_contents($pipes[2]);fclose($pipes[1]);fclose($pipes[2]);$closed=proc_close($process);$code=$timedout?124:($status&&!$status['running']?$status['exitcode']:$closed);$reply=json_decode($stdout,true);$ok=$code===0&&is_array($reply)&&!empty($reply['ok']);
        $DB->update_record('local_teachingaudit_event',(object)['id'=>$row->id,'callbackstatus'=>$ok?'delivered':'failed','callbackreply'=>json_encode(['exit_code'=>$code,'response'=>$reply,'stderr'=>substr($stderr,0,4000)],JSON_UNESCAPED_SLASHES)]);
        }
    }
    public static function observe_request_end(){
        global$DB;
        if($DB->is_transaction_started())return; // A rollback must not create evidence of an uncommitted mutation.
        $watch=self::$watch;self::$watch=[];
        foreach($watch as$w){
            [,,$grade,$ctx,$state]=self::state($w['cm'],$w['uid']);
            if(!$grade)continue;
            $latest=$DB->get_records('local_teachingaudit_event',['assignmentid'=>$w['cm']->instance,'studentid'=>$w['uid']],'id DESC','*',0,1);$row=$latest?reset($latest):null;
            if(!$row||!$row->payload)continue;$previous=json_decode($row->payload,true)['grade_snapshot'];$changed=false;
            foreach(['released_to_student','hidden','final_grade','workflowstate']as$field)if(json_encode($state[$field])!==json_encode($previous[$field]))$changed=true;
            if(!$changed)continue;
            \local_teachingaudit\event\visibility_observed::create(['objectid'=>(int)$grade->id,'context'=>$ctx,'relateduserid'=>$w['uid'],'userid'=>$w['actor'],'other'=>['source_native_sequence'=>$w['source_sequence'],'source_route'=>$_SERVER['SCRIPT_NAME']??'CLI']])->trigger();
        }
    }

}
