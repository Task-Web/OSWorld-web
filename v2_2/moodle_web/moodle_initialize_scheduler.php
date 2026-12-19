<?php
/** Initialise restored task schedules against this fresh site's scenario time. */
define('CLI_SCRIPT', true);
if (count($argv) !== 2 || !is_file($argv[1])) {
    throw new RuntimeException('Explicit Moodle configuration required');
}
require($argv[1]);
$transaction = $DB->start_delegated_transaction();
$count = 0;
// A restored source site ran later than this fresh scenario. Its execution
// watermark must not suppress scheduled work until that former time arrives.
$DB->set_field('task_scheduled', 'lastruntime', 0);
foreach (\core\task\manager::get_all_scheduled_tasks() as $task) {
    // The official API preserves the configured schedule, customisation and
    // disabled status, and calculates next runtime using the current clock.
    if (!\core\task\manager::configure_scheduled_task($task)) {
        throw new RuntimeException('Could not initialise native task schedule');
    }
    $count++;
}
$transaction->allow_commit();
echo json_encode(['scheduler_initialised'=>true, 'task_count'=>$count])."\n";
