CREATE TABLE IF NOT EXISTS clients (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	name text NOT NULL,
	website text NOT NULL UNIQUE,
	created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS campaigns (
	id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
	client_id uuid NOT NULL REFERENCES clients(id),
	goal text NOT NULL CHECK (goal IN ('sales', 'hiring', 'fundraising', 'thought_leadership')),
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
	sentences jsonb NOT NULL DEFAULT '[]', -- each sentence with the facts behind it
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
