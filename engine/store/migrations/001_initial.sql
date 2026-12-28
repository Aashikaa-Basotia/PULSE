CREATE SEQUENCE fencing_seq;

CREATE TABLE workflows (
  id            uuid PRIMARY KEY,
  type          text NOT NULL,
  client_key    text UNIQUE,              -- start-request idempotency (G7)
  input         jsonb NOT NULL,
  status        text NOT NULL,            -- RUNNING | COMPLETED | FAILED | CANCELLED
  result        jsonb,
  created_at    timestamptz DEFAULT now(),
  updated_at    timestamptz DEFAULT now()
);

CREATE TABLE workflow_events (
  workflow_id   uuid REFERENCES workflows(id),
  seq           int  NOT NULL,
  type          text NOT NULL,
  payload       jsonb NOT NULL,
  created_at    timestamptz DEFAULT now(),
  PRIMARY KEY (workflow_id, seq)          -- append-only; unique seq prevents double-append
);

CREATE TABLE tasks (
  id               uuid PRIMARY KEY,
  workflow_id      uuid NOT NULL REFERENCES workflows(id),
  kind             text NOT NULL,         -- WORKFLOW | ACTIVITY
  command_id       int,
  activity_name    text,
  args             jsonb,
  idempotency_key  text,                  -- workflow_id:command_id
  status           text NOT NULL,         -- PENDING | LEASED | DONE | DEAD
  attempt          int  NOT NULL DEFAULT 0,
  max_attempts     int  NOT NULL DEFAULT 5,
  run_at           timestamptz NOT NULL DEFAULT now(),
  lease_owner      text,
  lease_expires_at timestamptz,
  fencing_token    bigint,
  last_error       text
);
CREATE INDEX ON tasks (status, run_at);

CREATE TABLE activity_results (
  idempotency_key text PRIMARY KEY,       -- cached outcome for effectively-once (G4)
  result          jsonb NOT NULL,
  created_at      timestamptz DEFAULT now()
);

CREATE TABLE timers (
  id uuid PRIMARY KEY, workflow_id uuid NOT NULL, command_id int NOT NULL,
  fire_at timestamptz NOT NULL, fired boolean DEFAULT false
);
CREATE INDEX ON timers (fired, fire_at);

CREATE TABLE dead_letters (
  task_id uuid PRIMARY KEY, workflow_id uuid, activity_name text,
  args jsonb, attempts int, last_error text, died_at timestamptz DEFAULT now()
);

CREATE TABLE schedules (          -- cron-style workflow scheduling
  id uuid PRIMARY KEY, workflow_type text, input jsonb,
  cron text, next_run_at timestamptz, enabled boolean DEFAULT true
);
