<?php
namespace local_teachingaudit\event;
defined('MOODLE_INTERNAL')||die();
/** End-of-request observation after a native grade operation completed its cascades. */
class visibility_observed extends \core\event\base {
 protected function init(){ $this->data['crud']='u';$this->data['edulevel']=self::LEVEL_TEACHING;$this->data['objecttable']='assign_grades'; }
 public static function get_name(){return get_string('eventvisibilityobserved','local_teachingaudit');}
 public function get_description(){return "Actual student-grade visibility was observed after a native grade mutation; source audit sequence ".($this->other['source_native_sequence']??0).".";}
 public function get_url(){return new \moodle_url('/mod/assign/view.php',['id'=>$this->contextinstanceid]);}
}
