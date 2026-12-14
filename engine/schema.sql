PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, created_at TEXT NOT NULL,
  settings TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS programs(
  id TEXT PRIMARY KEY, title_fa TEXT, title_en TEXT, country TEXT,
  total_credits INTEGER, description TEXT
);
CREATE TABLE IF NOT EXISTS courses(
  id TEXT PRIMARY KEY, program_id TEXT NOT NULL REFERENCES programs(id),
  code TEXT, title_fa TEXT, title_en TEXT, semester_no INTEGER,
  credits INTEGER, level TEXT, prereqs TEXT NOT NULL DEFAULT '[]',
  objectives TEXT NOT NULL DEFAULT '[]', syllabus TEXT NOT NULL DEFAULT '[]',
  resources TEXT NOT NULL DEFAULT '[]', activities TEXT NOT NULL DEFAULT '[]',
  assessment TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS enrollments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER REFERENCES users(id),
  program_id TEXT REFERENCES programs(id), current_term INTEGER DEFAULT 1,
  status TEXT DEFAULT 'active', started_at TEXT
);
CREATE TABLE IF NOT EXISTS study_days(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, program_id TEXT,
  day TEXT NOT NULL, course_id TEXT, topic_index INTEGER,
  status TEXT NOT NULL DEFAULT 'pending', -- pending | done | carried | skipped
  source_day TEXT, note TEXT, completed_at TEXT,
  UNIQUE(user_id, program_id, day, course_id, topic_index)
);
CREATE TABLE IF NOT EXISTS assignments(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, course_id TEXT,
  title TEXT, kind TEXT, status TEXT DEFAULT 'todo', due TEXT, score REAL, max_score REAL
);
CREATE TABLE IF NOT EXISTS exams(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, course_id TEXT,
  kind TEXT, title TEXT, taken_at TEXT, score REAL, max_score REAL, details TEXT
);
CREATE TABLE IF NOT EXISTS exam_answers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, exam_id INTEGER REFERENCES exams(id),
  qid TEXT, question TEXT, answer TEXT, score REAL, max_score REAL, feedback TEXT
);
CREATE TABLE IF NOT EXISTS grades(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, program_id TEXT,
  course_id TEXT, term INTEGER, component TEXT, score REAL, max_score REAL, at TEXT
);
CREATE TABLE IF NOT EXISTS sim_results(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, program_id TEXT,
  scenario_id TEXT, score REAL, max_score REAL, details TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS oral_sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, course_id TEXT,
  kind TEXT, transcript TEXT, score REAL, max_score REAL, report TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS resources(
  id TEXT PRIMARY KEY, course_id TEXT, title TEXT, author TEXT, publisher TEXT,
  lang TEXT, year INTEGER, level TEXT, type TEXT, url TEXT, legal_status TEXT,
  access TEXT, download TEXT, translation TEXT, edition TEXT, checked_at TEXT,
  license TEXT
);
CREATE TABLE IF NOT EXISTS glossary(
  id INTEGER PRIMARY KEY AUTOINCREMENT, term_en TEXT, term_fa TEXT, term_ar TEXT, domain TEXT
);
CREATE TABLE IF NOT EXISTS lexicon_local(
  id INTEGER PRIMARY KEY AUTOINCREMENT, term TEXT, lang TEXT, translation TEXT, notes TEXT
);
CREATE TABLE IF NOT EXISTS translations(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  lesson_key TEXT NOT NULL UNIQUE,        -- course_id#topic_index
  target TEXT NOT NULL,
  blocks TEXT NOT NULL,                   -- JSON list of translated blocks
  block_count INTEGER, coverage REAL,
  engine TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, level TEXT, event TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS rewards(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, points INTEGER, reason TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS study_sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER, program_id TEXT, course_id TEXT, topic_index INTEGER,
  started_at TEXT NOT NULL, ended_at TEXT, minutes INTEGER, day TEXT NOT NULL, note TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions ON study_sessions(user_id, day);
CREATE TABLE IF NOT EXISTS skills(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, program_id TEXT, name TEXT, level INTEGER, at TEXT
);
CREATE INDEX IF NOT EXISTS idx_days ON study_days(user_id, day, status);
CREATE INDEX IF NOT EXISTS idx_grades ON grades(user_id, program_id);
