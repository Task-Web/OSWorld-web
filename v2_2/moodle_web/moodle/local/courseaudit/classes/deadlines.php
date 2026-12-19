<?php
namespace local_courseaudit;
defined('MOODLE_INTERNAL') || die();

/** Native facts only. No expected student, task deadline or approval is encoded. */
class deadlines {
    public static function assignment($assignmentid) {
        global $DB,$CFG;
        require_once($CFG->dirroot.'/mod/assign/locallib.php');
        $a=$DB->get_record('assign',['id'=>$assignmentid]);
        if(!$a)return null;
        $course=$DB->get_record('course',['id'=>$a->course],'*',MUST_EXIST);
        $cm=get_coursemodule_from_instance('assign',$a->id,$course->id,false,MUST_EXIST);
        $native=new \assign(\context_module::instance($cm->id),$cm,$course);
        $iso=static fn($n)=>(int)$n?gmdate('c',(int)$n):null;
        $row=['id'=>(int)$a->id,'course'=>$course->shortname,'course_shortname'=>$course->shortname,'idnumber'=>$cm->idnumber,'name'=>$a->name,
            'due_at'=>$iso($a->duedate),'cutoff_at'=>$iso($a->cutoffdate),'extensions'=>[],
            'deadline_snapshot_version'=>2,'deadline_overrides'=>['user'=>[],'group'=>[]],'group_memberships'=>[]];
        $flags=$DB->get_records('assign_user_flags',['assignment'=>$a->id]);$byuser=[];
        foreach($flags as$f)$byuser[(int)$f->userid]=$f;
        $overrides=$DB->get_records('assign_overrides',['assignid'=>$a->id],'id');
        foreach($overrides as$o){
            $row['deadline_overrides'][$o->userid?'user':'group'][]=(array)$o;
            if($o->userid&&!array_key_exists((int)$o->userid,$byuser))$byuser[(int)$o->userid]=null;
        }
        foreach(get_enrolled_users(\context_course::instance($a->course),'',0,'u.id') as$u)
            if(!array_key_exists((int)$u->id,$byuser))$byuser[(int)$u->id]=null;
        foreach($byuser as$uid=>$flag){
            $u=$DB->get_record('user',['id'=>$uid],'id,username');if(!$u)continue;
            $groups=array_map('intval',$DB->get_fieldset_sql('SELECT gm.groupid FROM {groups_members} gm JOIN {groups} g ON g.id=gm.groupid WHERE gm.userid=? AND g.courseid=? ORDER BY gm.groupid',[$uid,$a->course]));
            $override=$native->override_exists($uid);$relative=$native->get_instance($uid);
            $flagdue=(int)($flag->extensionduedate??0);$overdue=(int)($override->duedate??0);
            $base=(int)($override->duedate??$relative->duedate);
            $extension=max($flagdue,$overdue);$effective=max($base,$flagdue);
            $own=array_filter($overrides,static fn($o)=>(int)($o->userid??0)===$uid);
            $group=array_filter($overrides,static fn($o)=>$o->groupid&&in_array((int)$o->groupid,$groups,true));
            $source=$own?'user_override':($group?'group_override':($flagdue?'extension_flag':'default'));
            $row['extensions'][$u->username]=['userid'=>(int)$uid,'configured'=>$extension>0,
                'extension_due_at'=>$iso($extension),'due_at'=>$iso($effective),'cutoff_at'=>$iso($relative->cutoffdate),
                'source'=>$source,'raw_user_flags'=>$flag?(array)$flag:null,'group_ids'=>$groups];
            if($own)$row['extensions'][$u->username]['override_id']=(int)reset($own)->id;
            $row['group_memberships'][$u->username]=$groups;
        }
        return $row;
    }

    public static function course($courseid) {
        global $DB;
        $rows=[];
        foreach($DB->get_records('assign',['course'=>$courseid],'id','id')as$a){
            $r=self::assignment($a->id);$rows[$r['idnumber']?:'assign-'.$a->id]=$r;
        }
        return $rows;
    }
}
