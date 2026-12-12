-- Every database is created once, in a newly confirmed empty directory.
CREATE TABLE installation(id TEXT PRIMARY KEY, settings TEXT NOT NULL, last TEXT NOT NULL DEFAULT '');
CREATE TABLE bots(
 id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL, draft TEXT NOT NULL,
 published TEXT, revision INTEGER NOT NULL DEFAULT 1, validation TEXT, version INTEGER NOT NULL DEFAULT 0,
 enabled INTEGER NOT NULL DEFAULT 1, position INTEGER NOT NULL, current TEXT NOT NULL DEFAULT ''
);
CREATE TABLE versions(
 bot_id TEXT REFERENCES bots ON DELETE CASCADE, number INTEGER, revision INTEGER, profile TEXT NOT NULL,
 created REAL NOT NULL, PRIMARY KEY(bot_id,number), UNIQUE(bot_id,revision)
);
CREATE TABLE conversations(
 id TEXT PRIMARY KEY,bot_id TEXT NOT NULL REFERENCES bots ON DELETE CASCADE, title TEXT NOT NULL,
 directory TEXT NOT NULL, version INTEGER NOT NULL,workspace TEXT NOT NULL, workspace_root TEXT NOT NULL,
 visible INTEGER DEFAULT 1, updated REAL NOT NULL, thread TEXT NOT NULL DEFAULT '',
 FOREIGN KEY(bot_id,version) REFERENCES versions(bot_id,number) ON DELETE CASCADE, UNIQUE(bot_id,directory)
);
CREATE INDEX conversation_activity ON conversations(bot_id,updated DESC);
-- Empty identifiers here refer to the composer before first send, never to a default chat.
CREATE TABLE inputs(
 bot_id TEXT REFERENCES bots ON DELETE CASCADE,conversation_id TEXT NOT NULL,root_id TEXT NOT NULL,
 revision INTEGER NOT NULL, text TEXT NOT NULL, quote TEXT NOT NULL, files TEXT NOT NULL,
 selection TEXT, cursor INTEGER, mentions TEXT, PRIMARY KEY(bot_id,conversation_id,root_id)
);
CREATE TABLE scopes(
 conversation_id TEXT REFERENCES conversations ON DELETE CASCADE, root_id TEXT NOT NULL,
 active_run TEXT,PRIMARY KEY(conversation_id,root_id)
);
CREATE TABLE runs(
 id TEXT PRIMARY KEY, bot_id TEXT NOT NULL REFERENCES bots ON DELETE CASCADE,
 conversation_id TEXT NOT NULL REFERENCES conversations ON DELETE CASCADE,root_id TEXT NOT NULL,
 workspace TEXT NOT NULL, state TEXT NOT NULL, activity TEXT NOT NULL DEFAULT '',
 user_id TEXT NOT NULL, reply_id TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 1, started REAL NOT NULL,
 request TEXT NOT NULL, preview TEXT NOT NULL, agent TEXT NOT NULL, identity TEXT NOT NULL,
 native TEXT NOT NULL DEFAULT '', turn TEXT NOT NULL DEFAULT '', written INTEGER NOT NULL DEFAULT 0,
 accepted INTEGER NOT NULL DEFAULT 0, stop INTEGER NOT NULL DEFAULT 0, epoch INTEGER NOT NULL DEFAULT 0,
 usage TEXT, UNIQUE(user_id,attempt),
 FOREIGN KEY(conversation_id,root_id) REFERENCES scopes ON DELETE CASCADE
);
CREATE UNIQUE INDEX one_pending ON runs(conversation_id,root_id) WHERE state NOT IN ('done','failed','undelivered','stopped');
CREATE INDEX running_workspace ON runs(workspace,state);
CREATE TABLE native_sessions(
 agent TEXT,identity TEXT,native TEXT,conversation_id TEXT,root_id TEXT,
 PRIMARY KEY(agent,identity,native),FOREIGN KEY(conversation_id,root_id) REFERENCES scopes ON DELETE CASCADE
);
CREATE TABLE messages(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL UNIQUE,conversation_id TEXT NOT NULL,
 root_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL,
 quote TEXT NOT NULL, files TEXT NOT NULL, run_id TEXT NOT NULL REFERENCES runs ON DELETE CASCADE,
 FOREIGN KEY(conversation_id,root_id) REFERENCES scopes ON DELETE CASCADE
);
CREATE INDEX timeline ON messages(conversation_id,root_id,seq);
CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT,run_id TEXT REFERENCES runs ON DELETE CASCADE,
 kind TEXT NOT NULL, text TEXT NOT NULL, created REAL NOT NULL);
CREATE INDEX event_order ON events(run_id,seq);
CREATE TABLE receipts(key TEXT PRIMARY KEY,digest TEXT NOT NULL,bot_id TEXT REFERENCES bots ON DELETE CASCADE,
 conversation_id TEXT REFERENCES conversations ON DELETE CASCADE, result TEXT NOT NULL);
CREATE TABLE operations(id TEXT PRIMARY KEY,bot_id TEXT REFERENCES bots ON DELETE CASCADE,
 kind TEXT NOT NULL,request TEXT NOT NULL,state TEXT NOT NULL,created REAL NOT NULL);
