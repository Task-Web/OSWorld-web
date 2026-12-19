# Source and asset provenance

- MailHub and TeamChat use this repository's `mailhub_campus_web` and `teamchat_campus_web`
  application source. Their upstream ancestry is recorded in the root README.
  Shared frontend components select teacher behavior through the explicit
  `VITE_TEACHER_MODE` flag. There is no alternate frontend component tree or
  dated application snapshot.
- Moodle is the official [v4.5.15 source](https://github.com/moodle/moodle/tree/v4.5.15),
  distributed externally as `moodle-4.5.15.tar.gz`, SHA-256
  `4587c5d31027a919883a11cc2ece83f2c1ef837a60cfbb2548934cda01a0cb8e`.
  The installer retains its GPL-3.0-or-later license and source notices. Only
  `moodle/request_gate.php`, `moodle/local/courseaudit`,
  `moodle/local/teachingaudit` and `moodle/theme/teachingboost` are installed
  into Moodle here. The four Teaching Boost files retain the exact task-native
  source from `university_teacher_workflow/moodle_platform/moodle/theme/teachingboost`
  (also present in the original formal platform program). Its rubric renderer
  enforces the existing PS05 student-view boundary; it contains no scoring
  answers or private assessment data. The separate
  CLI-only `moodle/trusted_teacher_login.php` uses Moodle's password API to
  initialize the current attempt's teacher login. Both plugins use Moodle's native
  internal and post-commit observer registrations; the core event manager and
  transaction manager remain official source.
- Native initial databases, uploaded teaching files, public initial workspace,
  private role material and evaluator-only references are separately pinned HF
  assets. Input/media attribution travels with those assets. Neither those
  files nor run screenshots, audit records or provider credentials belong in
  this website repository.
