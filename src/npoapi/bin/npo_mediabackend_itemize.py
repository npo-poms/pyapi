#!/usr/bin/env python3
"""
Simple client to itemize an object via the NPO Backend API media endpoint

Deprecated: the itemize endpoint has been disabled in the media backend.
"""

import warnings

from npoapi import MediaBackend

from npoapi.data.mediaupdate import Itemize


def mediabackend_itemize():
    warnings.warn(
        "npo_mediabackend_itemize is deprecated: the itemize endpoint has been disabled",
        DeprecationWarning,
        stacklevel=2,
    )
    client = MediaBackend().command_line_client(
        description="DEPRECATED: the itemize endpoint has been disabled. Itemize a media object"
    )
    client.add_argument("mid", type=str, help="The mid")
    client.add_argument("start", type=str, help="start")
    client.add_argument("stop", type=str, help="stop")

    args = client.parse_args()
    mid, start, stop = args.mid, args.start, args.stop
    itemize = Itemize()
    itemize.mid = mid
    itemize.start = start
    itemize.stop = stop
    response = client.itemize(mid, itemize)
    print(response)


if __name__ == "__main__":
    mediabackend_itemize()
