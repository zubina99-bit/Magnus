"""Authentication rules checked with real sessions and isolated temporary databases."""
import os
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app, connect

from datetime import datetime, timezone
SAMPLE_TITLES=sorted(['Project submission: cloud computing','Statistics problem set','Database design assignment'])

class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'accounts.db')
        self.app = create_app(self.path)
        self.client = self.app.test_client()
        self.password = 'a-test-only-password-123'

    def tearDown(self):
        self.tmp.cleanup()

    def register(self, client=None, login='student-one'):
        return (client or self.client).post('/api/auth/register', json={'login_id':login,'password':self.password})

    def task(self, client=None):
        return (client or self.client).post('/api/tasks', json={'title':'Cloud computing paper','category':'College','due_at':'2032-11-25T21:00:00Z'})

    def test_public_entry_and_protected_planner_and_api(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/magnus', headers={'Sec-Fetch-Dest': 'document'}).status_code, 302)
        for path in ('tasks','events','availability','workspace'):
            self.assertEqual(self.client.get('/api/'+path).status_code, 401)
        self.assertEqual(self.task().status_code, 401)

    def test_legacy_planner_path_redirects_to_magnus(self):
        response=self.client.get('/planner')
        self.assertEqual(response.status_code,301)
        self.assertEqual(response.headers['Location'],'/magnus')
        self.assertEqual(self.client.get('/planner?view=tasks').headers['Location'],'/magnus?view=tasks')

    def test_session_header_signs_in_when_cookies_are_blocked(self):
        token=self.register().get_json()['session']
        blocked=self.app.test_client(use_cookies=False)
        self.assertEqual(blocked.get('/api/tasks').status_code, 401)
        self.assertEqual(blocked.get('/api/tasks', headers={'X-Planner-Session': token}).status_code, 200)
        self.assertEqual(blocked.get('/magnus').status_code, 200)
        self.assertEqual(blocked.post('/api/auth/logout', json={}, headers={'X-Planner-Session': token}).status_code, 200)
        self.assertEqual(blocked.get('/api/tasks', headers={'X-Planner-Session': token}).status_code, 401)

    def test_registration_uses_hash_and_http_only_session(self):
        response=self.register()
        self.assertEqual(response.status_code, 200)
        with closing(connect(self.path)) as db:
            account=db.execute('SELECT * FROM accounts').fetchone()
            self.assertNotEqual(account['password_hash'],self.password)
            self.assertTrue(account['password_hash'].startswith('scrypt:'))
            token=db.execute('SELECT token_hash FROM login_sessions').fetchone()['token_hash']
            self.assertNotEqual(token,self.client.get_cookie('ws-session').value)
        cookie=self.client.get_cookie('ws-session')
        self.assertTrue(cookie.http_only)
        self.assertEqual(cookie.same_site,'Strict')
        self.assertTrue(self.client.get('/api/auth/me').get_json()['authenticated'])

    def test_correct_and_incorrect_login_preserve_tasks(self):
        self.register(); saved=self.task().get_json()
        self.client.post('/api/auth/logout',json={})
        wrong=self.client.post('/api/auth/login',json={'login_id':'student-one','password':'a-wrong-password'})
        self.assertEqual(wrong.status_code,401)
        self.assertEqual(self.client.get('/api/tasks').status_code,401)
        right=self.client.post('/api/auth/login',json={'login_id':'STUDENT-ONE','password':self.password})
        self.assertEqual(right.status_code,200)
        self.assertEqual(self.client.get('/api/tasks').get_json(),[saved])

    def test_accounts_cannot_read_update_or_delete_each_others_data(self):
        self.register(); saved=self.task().get_json()
        other=self.app.test_client(); self.register(other,'student-two')
        self.assertEqual(other.get('/api/tasks').get_json(),[])
        for method,body in (('patch',{'completed':True}),('delete',None)):
            r=getattr(other,method)('/api/tasks/'+str(saved['id']),**({'json':body} if body else {}))
            self.assertEqual(r.status_code,404)
        self.assertEqual(self.client.get('/api/tasks').get_json(),[saved])

    def test_sessions_and_completed_tasks_survive_restart(self):
        self.register(); task=self.task().get_json()
        self.client.patch('/api/tasks/'+str(task['id']),json={'completed':True})
        restarted=create_app(self.path).test_client()
        restarted.set_cookie('ws-session',self.client.get_cookie('ws-session').value)
        self.assertTrue(restarted.get('/api/tasks').get_json()[0]['completed'])
        self.assertEqual(restarted.get('/magnus').status_code,200)

    def test_logout_revokes_session_even_if_cookie_is_replayed(self):
        self.register(); token=self.client.get_cookie('ws-session').value
        self.client.post('/api/auth/logout',json={})
        self.client.set_cookie('ws-session',token)
        self.assertEqual(self.client.get('/api/tasks').status_code,401)

    def test_expired_session_is_rejected(self):
        self.register()
        with closing(connect(self.path)) as db:
            db.execute('UPDATE login_sessions SET expires=0'); db.commit()
        self.assertEqual(self.client.get('/api/tasks').status_code,401)

    def test_five_wrong_passwords_trigger_rate_limit(self):
        self.register(); self.client.post('/api/auth/logout',json={})
        for _ in range(5):
            self.assertEqual(self.client.post('/api/auth/login',json={'login_id':'student-one','password':'a-wrong-password'}).status_code,401)
        self.assertEqual(self.client.post('/api/auth/login',json={'login_id':'student-one','password':self.password}).status_code,429)

    def test_invalid_credentials_and_duplicate_registration(self):
        self.assertEqual(self.client.post('/api/auth/register',json={'login_id':'ab','password':self.password}).status_code,400)
        self.assertEqual(self.client.post('/api/auth/register',json={'login_id':'valid','password':'short'}).status_code,400)
        self.assertEqual(self.client.post('/api/auth/register',json=['bad']).status_code,400)
        self.register()
        self.assertEqual(self.register().status_code,409)

    def test_cross_origin_mutations_rejected(self):
        self.register()
        self.assertEqual(self.client.post('/api/tasks',json={},headers={'Origin':'https://attacker.example'}).status_code,403)
        self.assertEqual(self.client.post('/api/auth/login',json={},headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)

    def test_demo_cookie_cannot_cross_accounts(self):
        self.register()
        self.client.post('/api/demo',json={'week_start':'2032-03-08','timezone':'America/Chicago'})
        cookie=self.client.get_cookie('ws-demo').value
        other=self.app.test_client(); self.register(other,'student-two'); other.set_cookie('ws-demo',cookie)
        self.assertEqual(other.get('/api/tasks').status_code,400)
        self.assertEqual(len(self.client.get('/api/tasks').get_json()),1)

    def test_existing_unowned_data_is_preserved_and_not_exposed(self):
        with closing(connect(self.path)) as db:
            db.execute("INSERT INTO tasks(title,category,due_at) VALUES ('Private legacy task','Personal','2032-11-25')"); db.commit()
        self.register()
        self.assertEqual(self.client.get('/api/tasks').get_json(),[])
        with closing(connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT title FROM tasks').fetchone()['title'],'Private legacy task')

    def test_admin_admin_opens_only_this_browsers_classroom_demo(self):
        self.register(); private=self.task().get_json()
        demo=self.app.test_client()
        self.assertEqual(demo.post('/api/auth/login',json={'login_id':'admin','password':'admin'}).status_code,200)
        self.assertTrue(demo.get('/api/auth/me').get_json()['classroom_demo'])
        titles=lambda c: sorted(t['title'] for t in c.get('/api/tasks').get_json())
        self.assertEqual(titles(demo),SAMPLE_TITLES)
        demo_task=self.task(demo).get_json()
        other=self.app.test_client()
        other.post('/api/auth/login',json={'login_id':'admin','password':'admin'})
        self.assertEqual(titles(other),SAMPLE_TITLES)
        self.assertEqual(self.client.get('/api/tasks').get_json(),[private])
        self.assertIn(demo_task,demo.get('/api/tasks').get_json())
        self.assertEqual(len(demo.get('/api/tasks').get_json()),4)

    def test_practice_planner_starts_with_overdue_project_and_client_meeting(self):
        self.client.post('/api/auth/login',json={'login_id':'admin','password':'admin'})
        tasks={t['title']:t for t in self.client.get('/api/tasks').get_json()}
        self.assertEqual(sorted(tasks),SAMPLE_TITLES)
        self.assertTrue(all(not t['completed'] for t in tasks.values()))
        now=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertLess(tasks['Project submission: cloud computing']['due_at'],now)
        self.assertGreater(tasks['Statistics problem set']['due_at'],now)
        events=self.client.get('/api/events').get_json()
        self.assertIn('Meeting with clients',[e['title'] for e in events])

    def test_classroom_relogin_restores_only_its_browser_workspace(self):
        self.client.post('/api/auth/login',json={'login_id':'admin','password':'admin'})
        task=self.task().get_json()
        self.client.post('/api/auth/logout',json={})
        self.assertEqual(self.client.get('/api/tasks').status_code,401)
        self.client.post('/api/auth/login',json={'login_id':'admin','password':'admin'})
        self.assertIn(task,self.client.get('/api/tasks').get_json())
        self.assertEqual(len(self.client.get('/api/tasks').get_json()),4)

    def test_classroom_password_does_not_weaken_personal_password_rule(self):
        self.assertEqual(self.client.post('/api/auth/register',json={'login_id':'student','password':'admin'}).status_code,400)
        self.assertEqual(self.client.post('/api/auth/login',json={'login_id':'student','password':'admin'}).status_code,400)

if __name__=='__main__': unittest.main()
