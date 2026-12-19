<?php
defined('MOODLE_INTERNAL') || die();
$observers=[];
$deadlineevents=['\\mod_assign\\event\\user_override_created','\\mod_assign\\event\\user_override_updated',
 '\\mod_assign\\event\\user_override_deleted','\\mod_assign\\event\\group_override_created',
 '\\mod_assign\\event\\group_override_updated','\\mod_assign\\event\\group_override_deleted',
 '\\core\\event\\course_module_created','\\core\\event\\course_module_updated','\\core\\event\\course_module_deleted'];
foreach($deadlineevents as$name){
 $observers[]=['eventname'=>$name,'callback'=>'\\local_courseaudit\\observer::capture','internal'=>true,'priority'=>900];
 $observers[]=['eventname'=>$name,'callback'=>'\\local_courseaudit\\observer::committed','internal'=>false,'priority'=>899];
}
foreach(['\\mod_forum\\event\\post_created','\\mod_forum\\event\\post_updated','\\mod_forum\\event\\post_deleted','\\mod_forum\\event\\discussion_created','\\mod_forum\\event\\discussion_deleted','\\core\\event\\group_created','\\core\\event\\group_updated','\\core\\event\\group_deleted','\\core\\event\\group_member_added','\\core\\event\\group_member_removed','\\core\\event\\course_created','\\core\\event\\course_updated','\\core\\event\\user_enrolment_created','\\core\\event\\user_enrolment_updated','\\core\\event\\user_enrolment_deleted','\\mod_assign\\event\\extension_granted','\\core\\event\\user_graded','\\core\\event\\grade_item_updated']as$name){
 $observers[]=['eventname'=>$name,'callback'=>'\\local_courseaudit\\observer::capture','internal'=>true,'priority'=>900];
 $observers[]=['eventname'=>$name,'callback'=>'\\local_courseaudit\\observer::committed','internal'=>false,'priority'=>899];
}
