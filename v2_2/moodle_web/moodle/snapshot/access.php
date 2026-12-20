<?php
/** Measure actual account access once; never infer it from course/group membership. */
function ns_access($state, $users, $courses, $cms, $all) {
    global $USER;
    $original = $USER;
    $out = ['course_access' => [], 'modules' => [], 'posts' => [], 'student_privileges' => []];
    if ($all) $out['grades'] = [];
    $posts = [];
    $nativeassignments = [];
    foreach ($state['posts'] as $post) $posts[$post['forumid']][] = $post;
    try {
        foreach ($users as $user) {
            $USER = $user;
            $system = context_system::instance();
            $out['student_privileges'][$user->username] = [
                'site_config' => has_capability('moodle/site:config', $system, $user->id),
                'role_manage' => has_capability('moodle/role:manage', $system, $user->id),
                'user_update' => has_capability('moodle/user:update', $system, $user->id),
            ];
            foreach ($courses as $short => $course) {
                $enrolled = is_enrolled(context_course::instance($course->id), $user->id, '', true);
                $accessible = can_access_course($course, $user, '', true);
                $out['course_access'][$short][$user->username] = (bool)$accessible;
                $info = $enrolled && $accessible ? get_fast_modinfo($course, $user->id) : null;
                foreach ($cms as $cm) {
                    if ($cm->course != $course->id) continue;
                    $usercm = $info ? $info->get_cm($cm->id) : null;
                    $visible = $usercm && $usercm->uservisible;
                    $out['modules'][(string)$cm->id][$user->username] = (bool)$visible;
                    $type = ns_table('modules')[$cm->module]->name;
                    if ($type === 'forum') {
                        $forum = ns_table('forum')[$cm->instance];
                        foreach ($posts[$forum->id] ?? [] as $post) {
                            $discussion = ns_table('forum_discussions')[$post['discussion_id']];
                            $nativepost = ns_table('forum_posts')[$post['id']];
                            $out['posts'][(string)$post['id']][$user->username] = $visible
                                ? (bool)forum_user_can_see_post($forum, $discussion, $nativepost, $user, $usercm) : false;
                        }
                    } elseif ($all && $type === 'assign') {
                        $key = $cm->idnumber ?: $short . '-cm-' . $cm->id;
                        $grade = $state['assignments'][$key]['grades'][$user->username] ?? null;
                        $context = context_module::instance($cm->id);
                        $assignment = $nativeassignments[$cm->id] ??= new assign($context, $cm, $course);
                        $shown = $visible && has_capability('mod/assign:view', $context, $user->id)
                            && $assignment->can_view_submission($user->id) && $grade && $grade['released'];
                        if ($shown) {
                            $itemid = $state['assignments'][$key]['grade_item_id'];
                            $nativegrade = ns_find('grade_grades', ['itemid' => $itemid, 'userid' => $user->id]);
                            $record = $nativegrade ? new grade_grade($nativegrade, false) : null;
                            if ($record) $record->load_grade_item();
                            $shown = $record && !$record->is_hidden();
                        }
                        $out['grades'][$key][$user->username] = (bool)$shown;
                    }
                }
            }
        }
    } finally {
        $USER = $original;
    }
    return $out;
}
