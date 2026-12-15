"""Reading a Reddit post out of what old.reddit.com/api/info.json answers."""

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
os.environ.setdefault("UMDL_PLATFORM", "desktop")

import reddit_posts  # noqa: E402
import umdl  # noqa: E402


class RedditPost(unittest.TestCase):
    def read(self, text):
        return umdl.reddit_read(text)

    def test_gallery_gives_the_originals_in_gallery_order(self):
        post = self.read(reddit_posts.gallery(3))
        self.assertEqual(post["title"], "Holiday photos")
        self.assertEqual(post["umdl"], ["files", ["https://i.redd.it/img00.jpg", "https://i.redd.it/img01.jpg",
                                                  "https://i.redd.it/img02.jpg"]])

    def test_single_image(self):
        self.assertEqual(self.read(reddit_posts.IMAGE)["umdl"], ["files", ["https://i.redd.it/qyvi7xrehmwh1.jpeg"]])

    def test_a_preview_address_becomes_the_original(self):
        text = reddit_posts.listing(reddit_posts.post(
            url="https://preview.redd.it/some-title-v0-abc123xyz.png?width=640&amp;s=k"))
        self.assertEqual(self.read(text)["umdl"], ["files", ["https://i.redd.it/abc123xyz.png"]])

    def test_video_gives_its_manifest_and_a_readable_title(self):
        post = self.read(reddit_posts.VIDEO)
        self.assertEqual(post["umdl"], ["video", "https://v.redd.it/abc123/DASHPlaylist.mpd"])
        self.assertEqual(post["title"], "Cat falls off shelf & lands")

    def test_link_to_another_site_is_passed_on_unescaped(self):
        self.assertEqual(self.read(reddit_posts.LINK)["umdl"], ["link", "https://clips.test/watch?v=9&t=1"])

    def test_crosspost_takes_the_media_of_the_post_it_came_from(self):
        post = self.read(reddit_posts.CROSSPOST)
        self.assertEqual((post["title"], post["umdl"]),
                         ("Look at this", ["video", "https://v.redd.it/orig99/DASHPlaylist.mpd"]))

    def test_a_comments_own_pictures_win_over_the_posts(self):
        self.assertEqual(self.read(reddit_posts.COMMENT)["umdl"],
                         ["files", ["https://i.redd.it/cpic1.png", "https://i.redd.it/cgif2.gif"]])

    def test_a_comment_without_pictures_leaves_the_post(self):
        text = reddit_posts.listing(reddit_posts.post(url="https://i.redd.it/postpic.png"),
                                    ("t1", {"id": "c1", "body": "nice"}))
        self.assertEqual(self.read(text)["umdl"], ["files", ["https://i.redd.it/postpic.png"]])

    def test_text_post_has_nothing(self):
        self.assertEqual(self.read(reddit_posts.TEXT)["umdl"], ["none", ""])
        with self.assertRaisesRegex(umdl.EngineError, "No photo or video in this post."):
            umdl.reddit_targets(self.read(reddit_posts.TEXT))

    def test_refusals_are_told_apart(self):
        for text, said in ((reddit_posts.BLOCK, "Reddit blocked the request."),
                           (reddit_posts.EMPTY, "Reddit did not show the post."),
                           ('{"message": "Forbidden", "error": 403}', "Reddit did not show the post."),
                           ("<html>something else</html>", "Reddit did not show the post.")):
            with self.assertRaisesRegex(umdl.EngineError, said):
                self.read(text)
        # A page meant for a person is told apart from data that holds no post.
        with self.assertRaises(umdl.RedditWall):
            self.read(reddit_posts.WALL)
        with self.assertRaises(umdl.EngineError) as caught:
            self.read(reddit_posts.EMPTY)
        self.assertNotIsInstance(caught.exception, umdl.RedditWall)

    def test_links_that_are_and_are_not_reddit_posts(self):
        for url in ("https://www.reddit.com/r/x/s/abc", "https://old.reddit.com/r/x/comments/1/", "https://redd.it/1abc"):
            self.assertEqual(umdl.plan_engines(url), ["reddit"], url)
        for url in ("https://i.redd.it/abc.jpg", "https://v.redd.it/abc123"):
            self.assertNotEqual(umdl.plan_engines(url), ["reddit"], url)


if __name__ == "__main__":
    unittest.main()
