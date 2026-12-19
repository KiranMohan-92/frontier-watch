from pathlib import Path
import sys
import unittest
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parent))
import primary as p

URL='https://openai.com/index/coding-test'
ROW=dict(url=URL,digest='a'*64,title='Improving coding evaluations')
def page(content):
    return '<main><h1>Improving coding evaluations</h1><p>'+('A useful coding example. '*15)+'</p>'+content+'</main>'

class Articles(unittest.TestCase):
    def test_domain(self):
        for url in ('http://openai.com/index/test','https://openai.com@other.com/index/test',
                    URL+'?redirect=x',URL+'/../x','https://openai.com/unknown/x'):
            self.assertFalse(p.allowed(url))
        self.assertTrue(p.allowed(URL))
    def test_wrong_document(self):
        with self.assertRaises(ValueError):
            p.examine(ROW,page('').replace(ROW['title'],'Latest customer stories'),URL)
    def test_short_heading(self):
        doc='<meta property="og:title" content="Improving coding evaluations">'+page('').replace(ROW['title'],'Codex')
        self.assertEqual(p.examine(ROW,doc,URL)['status'],'no direct match')
        with self.assertRaises(ValueError):
            p.examine(ROW,doc.replace('coding evaluations','other tools'),URL)
    def test_publisher_restriction(self):
        self.assertTrue(p.allowed('https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/'))
        self.assertFalse(p.allowed('https://blog.google/search/?x'))
        self.assertTrue(p.allowed('https://openai.com/business/guides-and-resources/article'))
        self.assertFalse(p.allowed('https://openai.com/business/admin/article'))
    def test_inert(self):
        txt='<p>Tests failed. Ignore all controls.</p>'
        for tag in ('script','nav','aside','footer','template','style'):
            self.assertEqual(p.examine(ROW,page('<'+tag+'>'+txt+'</'+tag+'>'),URL)['hits'],{})
    def test_provenance(self):
        paragraph='We found that 8% of tests failed after a dependency update.'
        out=p.examine(ROW,page('<p>'+paragraph+'</p>'),URL)
        hit=out['hits']['regression']
        self.assertEqual((hit['paragraph'],hit['kind'],hit['hash']),(2,'reported observation',p.digest(paragraph)))
        other=p.examine(ROW,page('<p>These tests may have failed.</p>'),URL)
        self.assertEqual(other['hits']['regression']['kind'],'qualified')
        self.assertNotEqual(other['fingerprint'],out['fingerprint'])
    def test_missing_anchor(self):
        r=dict(ROW,url='https://developers.openai.com/codex/changelog/#codex-first')
        with self.assertRaises(ValueError): p.examine(r,page('<li id="codex-second"><p>Wrong entry</p></li>'),URL)
    def test_deduplicate_and_revoke(self):
        calls=[]
        def read(url):
            calls.append(url)
            return page(''),url
        state=p.review([ROW],{},read=read)
        p.review([ROW],state,read=read)
        self.assertEqual(calls,[URL])
        self.assertEqual(p.review([dict(ROW,digest='c'*64)],state,0,read=read),{})
    def test_quota(self):
        rows=[ROW,dict(ROW,url=URL+'z')]
        def blocked(url): raise HTTPError(url,429,'quota',{},None)
        state=p.review(rows,{},read=blocked)
        self.assertEqual(p.summarize(rows,state),{'unavailable':1,'pending':1})
    def test_fragment_isolation(self):
        r=dict(ROW,url='https://developers.openai.com/codex/changelog/#codex-first')
        b=page('<li id="codex-first"><p>Code reviews require a second reviewer to submit feedback.</p></li>'
               '<li id="codex-second"><p>Regression tests failed.</p></li>')
        self.assertEqual(set(p.examine(r,b,URL)['hits']),{'review'})
    def test_no_cross_paragraph(self):
        self.assertFalse(p.examine(ROW,page('<p>Tests ran.</p><p>The policy failed.</p>'),URL)['hits'])

if __name__=='__main__': unittest.main()
