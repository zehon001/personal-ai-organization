-- Directory identities are the authority to reuse a path across conversations.
CREATE TABLE resource_dirs(
 bot_id TEXT REFERENCES bots ON DELETE CASCADE,conversation_id TEXT NOT NULL,
 path TEXT NOT NULL,kind TEXT NOT NULL,identity TEXT NOT NULL,PRIMARY KEY(bot_id,path)
);
CREATE TABLE skills(
 name TEXT PRIMARY KEY,description TEXT NOT NULL,source TEXT NOT NULL,sha256 TEXT NOT NULL,
 imported_at TEXT NOT NULL,enabled INTEGER NOT NULL,identity TEXT NOT NULL
);
CREATE TABLE skill_bindings(
 bot_id TEXT REFERENCES bots ON DELETE CASCADE,name TEXT REFERENCES skills,
 sha256 TEXT NOT NULL,PRIMARY KEY(bot_id,name)
);
CREATE TABLE deployments(
 bot_id TEXT NOT NULL,workspace TEXT NOT NULL,name TEXT NOT NULL,
 sha256 TEXT NOT NULL,identity TEXT NOT NULL,
 PRIMARY KEY(bot_id,workspace,name),
 FOREIGN KEY(bot_id,workspace) REFERENCES resource_dirs(bot_id,path) ON DELETE CASCADE
);
CREATE TABLE attachments(
 id TEXT PRIMARY KEY,bot_id TEXT REFERENCES bots ON DELETE CASCADE,
 conversation_id TEXT NOT NULL,name TEXT NOT NULL,mime TEXT NOT NULL,
 path TEXT NOT NULL UNIQUE,identity TEXT NOT NULL,size INTEGER NOT NULL,sha256 TEXT NOT NULL
);
CREATE TABLE artifacts(
 id INTEGER PRIMARY KEY AUTOINCREMENT,bot_id TEXT REFERENCES bots ON DELETE CASCADE,
 conversation_id TEXT REFERENCES conversations ON DELETE CASCADE,
 run_id TEXT REFERENCES runs ON DELETE CASCADE,workspace TEXT NOT NULL,
 path TEXT NOT NULL,sha256 TEXT NOT NULL,identity TEXT NOT NULL,size INTEGER NOT NULL,modified TEXT NOT NULL,
 UNIQUE(run_id,path,sha256)
);
-- Outlives the deleted scope. Cleared item by item after physical verification.
CREATE TABLE recycling(
 id INTEGER PRIMARY KEY,kind TEXT NOT NULL,path TEXT NOT NULL,identity TEXT NOT NULL,
 digest TEXT NOT NULL,parent TEXT NOT NULL
);
