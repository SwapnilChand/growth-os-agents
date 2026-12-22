from psycopg.types.json import Jsonb


def save_lead(c, submission_id, client_id, post_id, answers):
    """Save one form response. Return True if it is new, False if we already had it.
    """
    done = c.execute(
	"INSERT INTO leads (submission_id, client_id, post_id, answers) VALUES (%s, %s, %s, %s) ON CONFLICT (submission_id) DO NOTHING",
        (submission_id, client_id, post_id, Jsonb(answers)),
    )
    return done.rowcount == 1
