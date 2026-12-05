CREATE TABLE automation_project_limits (
 project_id text PRIMARY KEY REFERENCES projects, max_runs_per_day integer NOT NULL CHECK(max_runs_per_day BETWEEN 1 AND 1000)
);
CREATE TABLE automation_bot_limits (
 bot_id uuid PRIMARY KEY REFERENCES bots, max_runs_per_day integer NOT NULL CHECK(max_runs_per_day BETWEEN 1 AND 1000)
);
