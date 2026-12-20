<?php
/** Current native entities, with one cached read per underlying fact table. */
function ns_table($name) {
    global $DB;
    static $tables = [];
    if (!isset($tables[$name])) $tables[$name] = $DB->get_records($name, null, 'id');
    return $tables[$name];
}
function ns_group($rows, $field) {
    $out = [];
    foreach ($rows as $row) $out[$row->$field][] = $row;
    return $out;
}
function ns_find($table, $fields) {
    foreach (ns_table($table) as $row) {
        foreach ($fields as $field => $value) if ($row->$field != $value) continue 2;
        return $row;
    }
    return null;
}
function ns_fields($row, $fields) {
    $out = [];
    foreach ($fields as $type => $names) {
        foreach (explode(' ', $names) as $name) {
            [$key, $source] = array_pad(explode(':', $name), 2, $name);
            $value = $row->$source;
            $out[$key] = match ($type) {
                'int' => (int)$value, 'bool' => (bool)$value, 'float' => (float)$value,
                'iso' => ns_iso($value), 'html' => trim(strip_tags($value)),
                'raw' => $value,
            };
        }
    }
    return $out;
}
function ns_iso($value) { return $value ? gmdate('c', (int)$value) : null; }
function ns_hidden($value) { return (int)$value === 1 || (int)$value > time(); }
function ns_files($context, $component, $area, $item) {
    static $areas = [];
    $key = implode(':', [$context, $component, $area, $item]);
    if (!isset($areas[$key])) {
        $areas[$key] = [];
        foreach (get_file_storage()->get_area_files($context, $component, $area, $item, 'id', false) as $file) {
            $areas[$key][] = [
                'id' => (int)$file->get_id(), 'filename' => $file->get_filename(),
                'bytes' => (int)$file->get_filesize(), 'mimetype' => $file->get_mimetype(),
                'sha256' => hash('sha256', $file->get_content()),
                'created_at' => ns_iso($file->get_timecreated()), 'modified_at' => ns_iso($file->get_timemodified()),
            ];
        }
    }
    return $areas[$key];
}
function ns_accounts() {
    $path = dirname(getenv('TEACHER_PASSWORD_BASELINE') ?: '') . '/password_baseline.json';
    $baseline = is_file($path) ? json_decode(file_get_contents($path), true, 128, JSON_THROW_ON_ERROR) : [];
    $known = $baseline['accounts'] ?? [];
    $initial = $baseline['initial_usernames'] ?? array_merge(array_keys($known), ['ehart', 'ojames']);
    $updates = []; $logins = [];
    foreach (ns_table('logstore_standard_log') as $log) {
        if ($log->eventname === '\\core\\event\\user_password_updated') $updates[$log->relateduserid] = max($updates[$log->relateduserid] ?? 0, (int)$log->id);
        if ($log->eventname === '\\core\\event\\user_loggedin') $logins[$log->userid] = max($logins[$log->userid] ?? 0, (int)$log->id);
    }
    $out = [];
    foreach (ns_table('user') as $user) {
        if ($user->deleted || in_array($user->username, ['guest', 'siteadmin'], true)) continue;
        $old = $known[$user->username] ?? null;
        $out[$user->username] = ns_fields($user, [
            'int' => 'id', 'raw' => 'firstname lastname email idnumber auth',
            'bool' => 'suspended confirmed',
            'iso' => 'created_at:timecreated first_access_at:firstaccess last_login_at:lastlogin',
        ]) + [
            'password_update_log_id' => $updates[$user->id] ?? 0,
            'login_log_id' => $logins[$user->id] ?? 0,
            'force_password_change' => (bool)get_user_preferences('auth_forcepasswordchange', false, $user->id),
            'password_changed' => $old ? !hash_equals($old['password_fingerprint'], hash('sha256', $user->password)) : null,
            'created_since_baseline' => is_file($path) ? !in_array($user->username, $initial, true) : null,
            'identity_changed' => $old ? $old['email'] !== $user->email || $old['idnumber'] !== $user->idnumber : null,
        ];
    }
    return $out;
}
function ns_course($course, $teacher, $enrolments) {
    $methods = [];
    usort($enrolments, fn($a, $b) => $a->sortorder <=> $b->sortorder);
    foreach ($enrolments as $method) $methods[] = [
        'id' => (int)$method->id, 'method' => $method->enrol, 'status' => (int)$method->status,
        'enabled' => $method->status == ENROL_INSTANCE_ENABLED, 'roleid' => (int)$method->roleid,
        'enrol_start_at' => ns_iso($method->enrolstartdate), 'enrol_end_at' => ns_iso($method->enrolenddate),
        'default_duration_seconds' => (int)$method->enrolperiod,
    ];
    return ns_fields($course, [
        'int' => 'id category_id:category groupmode maximum_upload_bytes:maxbytes showreports',
        'raw' => 'shortname fullname idnumber format summary_html:summary language:lang',
        'bool' => 'visible showgrades enablecompletion showcompletionconditions groupmodeforce',
        'iso' => 'start_at:startdate end_at:enddate created_at:timecreated modified_at:timemodified',
        'html' => 'summary',
    ]) + [
        'category_name' => ns_table('course_categories')[$course->category]->name,
        'format_options' => course_get_format($course)->get_format_options(),
        'enrolment_methods' => $methods,
    ];
}
function ns_module($cm, $section, $short, $type) {
    return ns_fields($cm, [
        'int' => 'cmid:id groupmode groupingid completion_tracking:completion',
        'bool' => 'module_visible:visible completion_view:completionview',
    ]) + [
        'course_shortname' => $short, 'type' => $type,
        'section_visible' => (bool)$section->visible, 'section' => (int)$section->section,
        'availability' => $cm->availability ? json_decode($cm->availability, true) : null,
    ];
}
function ns_definition($context) {
    $area = ns_find('grading_areas', ['contextid' => $context, 'component' => 'mod_assign', 'areaname' => 'submissions']);
    if (!$area) return null;
    $definition = ns_find('grading_definitions', ['areaid' => $area->id, 'method' => 'rubric']);
    $out = ['active_method' => $area->activemethod ?: null,
        'status' => $definition ? (int)$definition->status : null,
        'definition_id' => $definition ? (int)$definition->id : null,
        'name' => $definition ? $definition->name : null,
        'options' => $definition ? (json_decode($definition->options ?: '{}', true) ?: []) : null,
        'criteria' => [], 'total_max' => 0];
    if (!$definition) return $out;
    $criteria = array_filter(ns_table('gradingform_rubric_criteria'), fn($row) => $row->definitionid == $definition->id);
    usort($criteria, fn($a, $b) => $a->sortorder <=> $b->sortorder);
    foreach ($criteria as $criterion) {
        $levels = [];
        foreach (ns_table('gradingform_rubric_levels') as $level) {
            if ($level->criterionid == $criterion->id) $levels[] = ['id' => (int)$level->id,
                'score' => (float)$level->score, 'definition' => trim(strip_tags($level->definition))];
        }
        usort($levels, fn($a, $b) => [$a['score'], $a['id']] <=> [$b['score'], $b['id']]);
        $maximum = $levels ? max(array_column($levels, 'score')) : null;
        $out['criteria'][] = ['id' => (int)$criterion->id, 'sortorder' => (int)$criterion->sortorder,
            'description' => trim(strip_tags($criterion->description)), 'levels' => $levels,
            'min' => $levels ? min(array_column($levels, 'score')) : null, 'max' => $maximum];
        $out['total_max'] += $maximum ?? 0;
    }
    return $out;
}
function ns_rubric($context, $gradeid, $suppressed) {
    $areas = ns_table('grading_areas');
    $definitions = ns_table('grading_definitions');
    $instances = array_filter(ns_table('grading_instances'), function($row) use($context, $gradeid, $areas, $definitions) {
        $definition = $definitions[$row->definitionid];
        $area = $areas[$definition->areaid];
        return $row->itemid == $gradeid && $area->contextid == $context
            && $area->component === 'mod_assign' && $area->areaname === 'submissions';
    });
    usort($instances, fn($a, $b) => [$b->timemodified, $b->id] <=> [$a->timemodified, $a->id]);
    $result = [];
    foreach ($instances as $instance) {
        $criteria = [];
        foreach (ns_table('gradingform_rubric_fillings') as $filling) {
            if ($filling->instanceid != $instance->id) continue;
            $criterion = ns_table('gradingform_rubric_criteria')[$filling->criterionid] ?? null;
            if (!$criterion) continue;
            $level = ns_table('gradingform_rubric_levels')[$filling->levelid] ?? null;
            $criteria[] = ['criterionid' => (int)$criterion->id, 'description' => $criterion->description,
                'sortorder' => (int)$criterion->sortorder,
                'selected_levelid' => $filling->levelid === null ? null : (int)$filling->levelid,
                'score' => $level === null ? null : (float)$level->score,
                'selected_level_description' => $level->definition ?? null,
                'remark' => trim(strip_tags($filling->remark ?? ''))];
        }
        usort($criteria, fn($a, $b) => $a['sortorder'] <=> $b['sortorder']);
        $definition = $definitions[$instance->definitionid];
        $options = json_decode($definition->options ?? '{}', true) ?? [];
        $visibility = ['rubric_description' => (bool)($options['showdescriptionstudent'] ?? true),
            'criterion_descriptions' => true, 'selected_level_descriptions' => true,
            'scores' => (bool)($options['showscorestudent'] ?? true),
            'criterion_remarks' => (bool)(($options['enableremarks'] ?? true) && ($options['showremarksstudent'] ?? true)),
            'always_show_definition' => (bool)($options['alwaysshowdefinition'] ?? true)];
        if ($suppressed) $visibility = array_merge($visibility, ['rubric_description' => false,
            'criterion_descriptions' => false, 'selected_level_descriptions' => false,
            'scores' => false, 'criterion_remarks' => false, 'enforced_by' => 'theme_teachingboost/server-renderer']);
        $result[] = ['student_visibility' => $visibility, 'options' => $options,
            'instanceid' => (int)$instance->id, 'status' => (int)$instance->status,
            'raterid' => (int)$instance->raterid, 'definition_name' => $definition->name,
            'modified_at' => ns_iso($instance->timemodified), 'criteria' => $criteria];
    }
    $active = array_values(array_filter($result, fn($row) => $row['status'] === 1));
    return ['current_instance' => $active[0] ?? ($result[0] ?? null),
        'latest_instance' => $result[0] ?? null, 'instances' => $result];
}
function ns_assignment($cm, $course, $common, $enrolments, $users) {
    global $out;
    $assignment = ns_table('assign')[$cm->instance];
    $context = context_module::instance($cm->id);
    $native = new assign($context, $cm, $course);
    $deadline = \local_courseaudit\deadlines::assignment($assignment->id);
    $item = ns_find('grade_items', ['courseid' => $course->id, 'itemtype' => 'mod',
        'itemmodule' => 'assign', 'iteminstance' => $assignment->id]);
    $record = $common + [
        'id' => (int)$assignment->id, 'name' => $assignment->name, 'intro' => trim(strip_tags($assignment->intro)),
        'due_at' => ns_iso($assignment->duedate), 'cutoff_at' => ns_iso($assignment->cutoffdate),
        'opens_at' => ns_iso($assignment->allowsubmissionsfromdate), 'maximum_grade' => (float)$assignment->grade,
        'marking_workflow' => (bool)$assignment->markingworkflow, 'submission_drafts' => (bool)$assignment->submissiondrafts,
        'grade_item_hidden' => $item ? ns_hidden($item->hidden) : null,
        'grade_item_id' => $item ? (int)$item->id : null, 'submission_settings' => [],
        'completion_on_submit' => (bool)$assignment->completionsubmit,
        'completion_requires_grade' => property_exists($cm, 'completionusegrade')
            ? (bool)$cm->completionusegrade : !is_null($cm->completiongradeitemnumber ?? null),
        'submission_statement_required' => (bool)$assignment->requiresubmissionstatement,
        'attached_instruction_files' => [], 'grading_definition' => ns_definition($context->id),
        'extensions' => $deadline['extensions'], 'grades' => [], 'submissions' => [],
    ];
    foreach (['intro', 'introattachment'] as $area) {
        foreach (ns_files($context->id, 'mod_assign', $area, 0) as $file) {
            $record['attached_instruction_files'][] = $file + ['area' => $area];
        }
    }
    foreach (ns_table('assign_plugin_config') as $setting) {
        if ($setting->assignment == $assignment->id && $setting->subtype === 'assignsubmission') {
            $record['submission_settings'][$setting->plugin][$setting->name] = $setting->value;
        }
    }
    $grades = array_filter(ns_table('assign_grades'), fn($row) => $row->assignment == $assignment->id);
    usort($grades, fn($a, $b) => [$b->attemptnumber, $b->id] <=> [$a->attemptnumber, $a->id]);
    $latestgrades = [];
    foreach ($grades as $grade) if (!isset($latestgrades[$grade->userid])) $latestgrades[$grade->userid] = $grade;
    $submissions = array_filter(ns_table('assign_submission'), fn($row) => $row->assignment == $assignment->id);
    usort($submissions, fn($a, $b) => [$b->attemptnumber, $b->id] <=> [$a->attemptnumber, $a->id]);
    $latestsubmissions = [];
    foreach ($submissions as $row) if (!isset($latestsubmissions[$row->userid])) $latestsubmissions[$row->userid] = $row;
    foreach ($users as $uid => $user) {
        $flags = ns_find('assign_user_flags', ['assignment' => $assignment->id, 'userid' => $uid]);
        $due = $deadline['extensions'][$user->username]['due_at']
            ?? ns_iso($native->override_exists($uid)->duedate ?? $native->get_instance($uid)->duedate);
        $grade = $latestgrades[$uid] ?? null;
        $final = $item ? ns_find('grade_grades', ['itemid' => $item->id, 'userid' => $uid]) : null;
        $submission = $latestsubmissions[$uid] ?? null;
        if ($grade || $final) {
            $comment = $grade ? ns_find('assignfeedback_comments', ['assignment' => $assignment->id, 'grade' => $grade->id]) : null;
            $hidden = ($item ? ns_hidden($item->hidden) : true) || ($final ? ns_hidden($final->hidden) : false);
            $workflow = $flags->workflowstate ?? '';
            $suppressed = $cm->idnumber === 'PHYS201-PS05' && ($out['private_rubric_policy']['server_side_student_rubric_suppressed'] ?? false);
            $record['grades'][$user->username] = [
                'userid' => (int)$uid, 'raw_grade' => $grade && $grade->grade >= 0 ? (float)$grade->grade : null,
                'grade' => $final && $final->finalgrade !== null ? (float)$final->finalgrade : null,
                'final_grade' => $final && $final->finalgrade !== null ? (float)$final->finalgrade : null,
                'late_effective_due_at' => $due, 'overridden' => !empty($final->overridden),
                'feedback' => $comment ? trim(strip_tags($comment->commenttext)) : '',
                'gradebook_feedback' => $final ? trim(strip_tags($final->feedback ?? '')) : '',
                'workflowstate' => $workflow, 'hidden' => $hidden,
                'released' => !$hidden && ($final && !empty($final->overridden) ? $final->finalgrade !== null : (!$assignment->markingworkflow || $workflow === 'released') && $grade && $grade->grade >= 0),
                'graded_at' => $grade ? ns_iso($grade->timemodified) : null,
                'rubric' => $grade ? ns_rubric($context->id, $grade->id, $suppressed) : null,
                'submitted_at' => $submission ? ns_iso($submission->timemodified) : null,
                'submission_id' => $submission ? (int)$submission->id : null,
            ];
        }
        if ($submission && $submission->status !== 'new') {
            $online = ns_find('assignsubmission_onlinetext', ['submission' => $submission->id]);
            $record['submissions'][$user->username] = [
                'id' => (int)$submission->id, 'status' => $submission->status,
                'submitted_at' => ns_iso($submission->timemodified), 'attempt' => (int)$submission->attemptnumber,
                'files' => ns_files($context->id, 'assignsubmission_file', 'submission_files', $submission->id),
                'online_text' => $online ? $online->onlinetext : null, 'late_effective_due_at' => $due,
            ];
        }
    }
    foreach (['deadline_snapshot_version', 'deadline_overrides', 'group_memberships'] as $field) $record[$field] = $deadline[$field];
    return $record;
}
function ns_forum(&$out, $cm, $course, $common) {
    $forum = ns_table('forum')[$cm->instance];
    $out['forums'][$forum->id] = $common + ns_fields($forum, [
        'int' => 'id force_subscription:forcesubscribe maximum_upload_bytes:maxbytes '
            . 'maximum_attachments:maxattachments',
        'raw' => 'name forum_type:type',
    ]) + ['idnumber' => $cm->idnumber, 'effective_groupmode' => (int)groups_get_activity_groupmode($cm, $course)];
    foreach (ns_table('forum_discussions') as $discussion) {
        if ($discussion->forum != $forum->id) continue;
        foreach (ns_table('forum_posts') as $post) {
            if ($post->discussion != $discussion->id) continue;
            $private = (int)($post->privatereplyto ?? 0);
            $out['posts'][$post->id] = ns_fields($post, [
                'int' => 'id parent format:messageformat created modified',
                'raw' => 'subject message', 'html' => 'body_text:message',
            ]) + ns_fields($discussion, [
                'int' => 'discussion_id:id discussion_groupid:groupid discussion_firstpost:firstpost',
                'raw' => 'discussion_name:name', 'bool' => 'discussion_pinned:pinned',
            ]) + [
                'course_shortname' => $course->shortname, 'forumid' => (int)$forum->id,
                'discussion_locked_at' => $discussion->timelocked ? (int)$discussion->timelocked : null,
                'author_username' => ns_table('user')[$post->userid]->username,
                'private_reply_to_userid' => $private,
                'private_reply_to_username' => $private ? (ns_table('user')[$private]->username ?? null) : null,
                'attachments' => ns_files(context_module::instance($cm->id)->id, 'mod_forum', 'attachment', $post->id),
            ];
        }
    }
}
function ns_rubric_policy() {
    global $PAGE;
    $cm = ns_find('course_modules', ['idnumber' => 'PHYS201-PS05']);
    if (!$cm) return [];
    $PAGE->set_context(context_module::instance($cm->id));
    $PAGE->set_url('/mod/assign/view.php', ['id' => $cm->id]);
    $renderer = $PAGE->get_renderer('gradingform_rubric');
    $class = get_class($renderer);
    $file = (new ReflectionClass($renderer))->getFileName();
    $definition = ns_definition(context_module::instance($cm->id)->id);
    return ['server_side_student_rubric_suppressed' => $class === 'theme_teachingboost_gradingform_rubric_renderer',
        'teacher_rubric_method_selected' => ($definition['active_method'] ?? null) === 'rubric',
        'teacher_rubric_enabled' => ($definition['active_method'] ?? null) === 'rubric' && ($definition['status'] ?? null) === 20,
        'renderer_class' => $class, 'renderer_file' => $file, 'renderer_sha256' => hash_file('sha256', $file)];
}
function ns_gradebooks($courses) {
    $out = [];
    foreach ($courses as $short => $course) {
        $items = array_filter(ns_table('grade_items'), fn($row) => $row->courseid == $course['id']);
        $total = null;
        foreach ($items as $item) if ($item->itemtype === 'course') $total = $item;
        $category = $total ? (ns_table('grade_categories')[$total->iteminstance] ?? null) : null;
        foreach ($course['enrolments'] as $username => $enrolment) {
            $uid = $enrolment['userid'];
            $grade = $total ? ns_find('grade_grades', ['itemid' => $total->id, 'userid' => $uid]) : null;
            $contributing = [];
            foreach ($items as $item) {
                if ($item->itemtype === 'course') continue;
                $value = ns_find('grade_grades', ['itemid' => $item->id, 'userid' => $uid]);
                $contributing[] = ns_fields($item, [
                    'int' => 'id', 'raw' => 'itemtype itemmodule itemname',
                    'float' => 'grademin grademax aggregationcoef aggregationcoef2',
                    'bool' => 'weightoverride needsupdate',
                ]) + [
                    'categoryid' => $item->categoryid === null ? null : (int)$item->categoryid,
                    'iteminstance' => $item->iteminstance === null ? null : (int)$item->iteminstance,
                    'final_grade' => $value && $value->finalgrade !== null ? (float)$value->finalgrade : null,
                    'excluded' => $value ? (bool)$value->excluded : false,
                    'hidden' => (bool)$item->hidden || ($value && (bool)$value->hidden),
                    'overridden' => $value ? (bool)$value->overridden : false];
            }
            $out[$short][$username] = ['source' => 'native Moodle grade API', 'read_only' => true,
                'course_item_id' => $total ? (int)$total->id : null,
                'actual_total' => $grade && $grade->finalgrade !== null ? (float)$grade->finalgrade : null,
                'course_total_overridden' => $grade ? (bool)$grade->overridden : false,
                'native_aggregation_type' => $category ? (int)$category->aggregation : null,
                'needsupdate' => $total ? (bool)$total->needsupdate : null,
                'aggregation_config' => $category ? ns_fields($category, [
                    'bool' => 'aggregateonlygraded aggregateoutcomes aggregatesubcats',
                    'int' => 'keephigh droplow',
                ]) : null,
                'contributing_items' => $contributing];
        }
    }
    return $out;
}
function ns_course_creation($teacher) {
    global $CFG;
    $categories = [];
    foreach (ns_table('course_categories') as $category) $categories[] = [
        'id' => (int)$category->id, 'name' => $category->name, 'parent' => (int)$category->parent,
        'visible' => (bool)$category->visible,
        'teacher_create' => has_capability('moodle/course:create', context_coursecat::instance($category->id), $teacher),
        'teacher_manage' => has_capability('moodle/category:manage', context_coursecat::instance($category->id), $teacher)];
    $events = [];
    foreach (ns_table('logstore_standard_log') as $log) {
        if ($log->eventname === '\\core\\event\\course_created') $events[] = [
            'log_id' => (int)$log->id, 'course_id' => (int)$log->courseid,
            'object_id' => (int)$log->objectid, 'actor_username' => ns_table('user')[$log->userid]->username,
            'created_at' => ns_iso($log->timecreated), 'origin' => $log->origin];
    }
    return ['teacher_system_create' => has_capability('moodle/course:create', context_system::instance(), $teacher),
        'creator_new_role' => ns_table('role')[$CFG->creatornewroleid]->shortname,
        'categories' => $categories, 'native_creation_events' => $events];
}
