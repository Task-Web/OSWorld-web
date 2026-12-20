<?php
defined('MOODLE_INTERNAL') || die();
$observers=[];
foreach(['\\mod_assign\\event\\submission_graded','\\mod_assign\\event\\workflow_state_updated','\\core\\event\\user_graded','\\core\\event\\grade_item_updated','\\local_teachingaudit\\event\\visibility_observed']as$name){
 $observers[]=['eventname'=>$name,'callback'=>'\\local_teachingaudit\\observer::capture','internal'=>true,'priority'=>900];
 $observers[]=['eventname'=>$name,'callback'=>'\\local_teachingaudit\\observer::committed','internal'=>false,'priority'=>899];
}
