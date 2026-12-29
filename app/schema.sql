CREATE TABLE IF NOT EXISTS clients (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	name text NOT NULL,
	website text NOT NULL UNIQUE,
	created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS campaigns (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	client_id uuid NOT NULL REFERENCES clients(id),
	goal text NOT NULL CHECK (goal IN ('sales', 'fundraising', 'thought_leadership')),
	audience text NOT NULL,
	offer text NOT NULL,
	cta text NOT NULL,
	created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS posts (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	client_id uuid NOT NULL REFERENCES clients(id),
	campaign_id uuid NOT NULL REFERENCES campaigns(id),
	body text NOT NULL,
	sentences jsonb NOT NULL DEFAULT '[]',
	status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'rejected', 'published')),
	created_at timestamptz NOT NULL DEFAULT now()
);

-- A fact the Researcher found. It is saved only if the quote is on the page and the Fact checker agrees.
CREATE TABLE IF NOT EXISTS facts (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	client_id uuid NOT NULL REFERENCES clients(id),
	claim text NOT NULL,
	quote text NOT NULL,
	source_url text NOT NULL,
	created_at timestamptz NOT NULL DEFAULT now(),
	UNIQUE (client_id, source_url, quote)
);

-- One form response. client_id and post_id are empty when the post id was missing or unknown.
CREATE TABLE IF NOT EXISTS leads (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	submission_id text NOT NULL UNIQUE,
	client_id uuid REFERENCES clients(id),
	post_id uuid REFERENCES posts(id),
	answers jsonb NOT NULL,
	created_at timestamptz NOT NULL DEFAULT now()
);

-- One run of one agent, with its full message history for debugging.
CREATE TABLE IF NOT EXISTS agent_runs (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	client_id uuid NOT NULL REFERENCES clients(id),
	agent text NOT NULL,
	status text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'step_limit', 'failed')),
	messages jsonb NOT NULL DEFAULT '[]',
	input_tokens int NOT NULL DEFAULT 0,
	output_tokens int NOT NULL DEFAULT 0,
	error text,
	created_at timestamptz NOT NULL DEFAULT now()
);

-- An agent run waiting for the worker. The row is deleted when the run finishes.
CREATE TABLE IF NOT EXISTS jobs (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	run_id uuid NOT NULL REFERENCES agent_runs(id),
	args jsonb NOT NULL,
	attempts int NOT NULL DEFAULT 0,
	lease_until timestamptz, -- empty until a worker takes the job; after this time another worker may take it
	created_at timestamptz NOT NULL DEFAULT now()
);

-- Columns added after the first version. A table that already exists gets them here.
ALTER TABLE posts ADD COLUMN IF NOT EXISTS editor_notes jsonb NOT NULL DEFAULT '[]';
ALTER TABLE posts ADD COLUMN IF NOT EXISTS reviewed_by text;
ALTER TABLE posts ADD COLUMN IF NOT EXISTS reviewed_at timestamptz;
-- The run that wrote the post. UNIQUE, so a run that is tried again cannot save a second draft.
ALTER TABLE posts ADD COLUMN IF NOT EXISTS run_id uuid UNIQUE REFERENCES agent_runs(id);
-- Hiring is no longer a goal. A table that already exists needs its rule replaced.
ALTER TABLE campaigns DROP CONSTRAINT IF EXISTS campaigns_goal_check;
ALTER TABLE campaigns ADD CONSTRAINT campaigns_goal_check CHECK (goal IN ('sales', 'fundraising', 'thought_leadership'));
-- A company can have one research run at a time, so a double click cannot start two.
CREATE UNIQUE INDEX IF NOT EXISTS one_research_per_client ON agent_runs (client_id) WHERE agent = 'researcher' AND status = 'running';
-- The page's title, date and the text around the quote. The Fact checker reads it to work out the period.
ALTER TABLE facts ADD COLUMN IF NOT EXISTS context text NOT NULL DEFAULT '';
-- The campaign's Tally form. Empty until its first post is approved.
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS form_url text;
