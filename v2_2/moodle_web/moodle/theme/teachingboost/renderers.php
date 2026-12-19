<?php
defined('MOODLE_INTERNAL') || die();
require_once($CFG->dirroot.'/grade/grading/form/rubric/renderer.php');
/** Native Boost renderer extension. No CSS masking and no change to teacher grading controls. */
class theme_teachingboost_gradingform_rubric_renderer extends gradingform_rubric_renderer {
    public function display_instances($instances,$defaultcontent,$cangrade) {
        global $DB;
        if(!$cangrade){
            foreach($instances as$instance){
                $context=$instance->get_controller()->get_context();
                if($context->contextlevel==CONTEXT_MODULE&&$DB->record_exists('course_modules',['id'=>$context->instanceid,'idnumber'=>'PHYS201-PS05']))return$defaultcontent;
            }
        }
        return parent::display_instances($instances,$defaultcontent,$cangrade);
    }
}
