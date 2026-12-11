#!/usr/bin/env python3
"""
Simple client to upload and transcode a file to the NPO Backend API media endpoint
"""

import argparse

from npoapi import MediaBackend


def _boolean(value: str) -> bool:
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    raise argparse.ArgumentTypeError(f"expected true or false, not '{value}'")


def mediabackend_upload():
    client = MediaBackend().command_line_client(
        description="Upload and transcode a file"
    )
    client.add_argument("mid", type=str, nargs="?", help="The mid")
    client.add_argument("file", type=str, nargs="?", help="The file")
    client.add_argument(
        "--no-progress",
        action="store_true",
        help="Don't report upload progress and timing (which goes to stderr)",
    )

    client.add_argument(
        "--log",
        type=_boolean,
        default=True,
        metavar="true|false",
        help="When transcoding a video: whether the server should stream its log in the response (default: true)",
    )

    client.add_argument(
        "--chunked",
        action="store_true",
        help="Send the file with 'Transfer-Encoding: chunked' rather than with a Content-Length header",
    )

    args = client.parse_args()
    mid, file = args.mid, args.file

    client.upload(
        mid=mid,
        file=file,
        progress=not args.no_progress,
        log=args.log,
        chunked=args.chunked,
    )


if __name__ == "__main__":
    mediabackend_upload()
