from hashlib import sha256
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application, RequestHandler
from scena_web.domain_redirect import with_legacy_redirects
from scena_web.pdf_tools import digest
import re

class Missing(RequestHandler):
    def get(self, *args):
        self.set_status(404)
    post = get


class DownloadTest(AsyncHTTPTestCase):
    def get_app(self):
        return with_legacy_redirects(Application([(r'/.*',Missing)]))

    def get(self,path,host='scena.life',**other):
        return self.fetch(path,headers={'Host':host},follow_redirects=False,**other)

    def test_pin_editor_and_mmc(self):
        for path,helper in [('/', 'registry-v1.js'), ('/en/', 'registry-v1.js'), ('/ru/', 'registry-v1.js'),
                            ('/?utm_source=youtube','registry-v1.js'), ('/mmc/', 'mmc-v1.js')]:
            with self.subTest(path=path):
                page=self.get(path)
                self.assertEqual(page.code,200)
                asset=self.get('/card-pdf/'+helper)
                self.assertEqual(asset.code,200)
                self.assertEqual(asset.headers['Access-Control-Allow-Origin'],'*')
                self.assertIn(b'sha384-'+digest(asset.body).encode(),page.body)
                self.assertNotRegex(page.body, rb'JVBERi0[A-Za-z0-9+/]{15}')
                if 'utm' in path:
                    policy=re.search(b'Content-Security-Policy" content="([^"]+)',page.body)[1]
                    self.assertIn(b'/api/funnel/client.js',policy)
                    self.assertIn(b'/card-pdf/registry-v1.js',policy)
                if 'mmc' in path:
                    self.assertLessEqual(len(page.body),282979)
                    self.assertNotIn(b'79474444',page.body)
                    self.assertIn(b'data-scena-send>',page.body)
                    self.assertIn(b'data-scena-pdf>',page.body)

    def test_old_pdf_and_new_pdf(self):
        old = self.get('/card-pdf/v1.js')
        new = self.get('/card-pdf/registry-v1.js')
        self.assertEqual(old.code, 200)
        self.assertEqual(new.code, 200)
        self.assertEqual(digest(old.body), 'aR+pp4pusb7Ny8j5w6OA+CCGCkdtP0FVXdHQKKft9vLljA8Auq/C+FD3x1dWWRFk')
        self.assertNotIn(b'registryStamp', old.body)
        self.assertIn(b'registryStamp', new.body)
        self.assertNotEqual(self.get('/card-pdf/registry-v1.js', 'mbstudio.scena.life').code, 200)

    def test_immutable_mmc_and_scope(self):
        path='/card-pdf/mmc-v1.pdf'
        response=self.get(path)
        self.assertEqual(response.headers['Content-Type'],'application/pdf')
        self.assertEqual(sha256(response.body).hexdigest(),'4c3abb9ee33abf28382e57691cc8743b85cf149e4e2883750546cc342a269d77')
        self.assertIn(digest(response.body).encode(),self.get('/card-pdf/mmc-v1.js').body)
        self.assertNotEqual(self.get(path,'mbstudio.scena.life').code,200)
        self.assertNotEqual(self.get(path,method='POST',body='').code,200)
        self.assertNotEqual(self.get('/card-pdf/other.pdf').code,200)
