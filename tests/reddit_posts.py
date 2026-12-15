"""What old.reddit.com/api/info.json answers for the kinds of post UMDL reads,
cut down to the parts that matter and a few that must be ignored."""

import json

BLOCK = ("<html><body><h1>whoa there, pardner!</h1><p>You've been blocked by network security. "
         "If you think you've been blocked by mistake, file a ticket below.</p></body></html>")

# What Shortcuts makes of the page Reddit puts in front of a mature post: the
# page's text, which is a link and the drawing's style sheet. From a device log.
WALL = "Skip to main content .snoo-cls-11,.snoo-cls-9{stroke-width:0}.snoo-cls-9{fill:#842123}.snoo-cls-11{fill:#ffc49c} "

EMPTY = json.dumps({"kind": "Listing", "data": {"children": []}})


def listing(*things):
    """Reddit's answer for the things asked about: (kind, data) pairs."""
    return json.dumps({"kind": "Listing", "data": {"after": None, "children": [
        {"kind": kind, "data": dict(data, name="%s_%s" % (kind, data["id"]))} for kind, data in things]}})


def post(post_id="1abcde", title="A post", **more):
    data = {"id": post_id, "title": title, "subreddit": "me_irl", "is_video": False, "over_18": False,
            "url": "https://www.reddit.com/r/me_irl/comments/%s/a_post/" % post_id,
            "thumbnail": "https://b.thumbs.redditmedia.com/small.jpg"}
    data.update(more)
    return ("t3", data)


def metadata(n, kind="image/jpg"):
    """Gallery details as Reddit gives them: a dictionary in no useful order,
    each picture with its resized copies (`p`) and its source (`s`)."""
    return {"img%02d" % i: {"status": "valid", "e": "Image", "m": kind, "id": "img%02d" % i,
                            "p": [{"u": "https://preview.redd.it/img%02d.jpg?width=108&amp;s=x" % i, "x": 108, "y": 81}],
                            "s": {"u": "https://preview.redd.it/img%02d.jpg?width=4000&amp;format=pjpg&amp;s=y" % i,
                                  "x": 4000, "y": 3000}}
            for i in reversed(range(n))}


def gallery(n, title="Holiday photos"):
    return listing(post("1gal", title, is_gallery=True, url="https://www.reddit.com/gallery/1gal",
                        gallery_data={"items": [{"media_id": "img%02d" % i, "id": 900 + i} for i in range(n)]},
                        media_metadata=metadata(n)))


IMAGE = listing(post("1abcde", "A picture", post_hint="image",
                     url="https://i.redd.it/qyvi7xrehmwh1.jpeg",
                     url_overridden_by_dest="https://i.redd.it/qyvi7xrehmwh1.jpeg",
                     preview={"images": [{"source": {"url": "https://preview.redd.it/qyvi7xrehmwh1.jpeg?auto=webp&amp;s=z"}}]}))

VIDEO = listing(post("1vid", "Cat falls off shelf &amp; lands", is_video=True, url="https://v.redd.it/abc123",
                     media={"reddit_video": {
                         "fallback_url": "https://v.redd.it/abc123/DASH_1080.mp4?source=fallback",
                         "dash_url": "https://v.redd.it/abc123/DASHPlaylist.mpd?a=1&amp;v=1&amp;f=sd",
                         "hls_url": "https://v.redd.it/abc123/HLSPlaylist.m3u8?a=1", "height": 1080}}))

LINK = listing(post("1lnk", "Seen elsewhere", url="https://clips.test/watch?v=9&amp;t=1",
                    url_overridden_by_dest="https://clips.test/watch?v=9&amp;t=1"))

TEXT = listing(post("1txt", "Just words", is_self=True, selftext="Nothing to see."))

CROSSPOST = listing(post("1xp", "Look at this", url="https://v.redd.it/orig99",
                         crosspost_parent_list=[dict(post("1orig", "The original", is_video=True,
                                                          url="https://v.redd.it/orig99",
                                                          media={"reddit_video": {
                                                              "dash_url": "https://v.redd.it/orig99/DASHPlaylist.mpd"}})[1])]))

# A link to a comment: the post, and the comment with a picture in it.
COMMENT = listing(post("1cmt", "Post with a talkative thread", url="https://i.redd.it/postpic.png"),
                  ("t1", {"id": "kc0mm3nt", "body": "here you go", "media_metadata": {
                      "cpic1": {"status": "valid", "e": "Image", "m": "image/png", "id": "cpic1",
                                "s": {"u": "https://preview.redd.it/cpic1.png?width=900&amp;s=q", "x": 900, "y": 600}},
                      "cgif2": {"status": "valid", "e": "AnimatedImage", "m": "image/gif", "id": "cgif2",
                                "s": {"gif": "https://i.redd.it/cgif2.gif", "mp4": "https://preview.redd.it/cgif2.gif?format=mp4"}},
                      "gone3": {"status": "failed"}}}))
