import datetime
import os
from typing import Callable, Union

import boto3
import botocore
from botocore.exceptions import ClientError

from npoapi.base import NpoApiBase

BUCKETS = {"prod": "poms-prd-input", "acc": "poms-acc-input", "test": "poms-tst-input"}

DateLike = Union[str, datetime.datetime, datetime.date]


def _as_utc(value: DateLike | None) -> datetime.datetime | None:
    """Coerce an ISO-8601 string, date or datetime into an aware UTC datetime.

    S3 reports LastModified as a timezone-aware datetime, so naive input is
    assumed to be UTC rather than raising on the comparison.
    """
    if value is None:
        return None
    if isinstance(value, str):
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    elif isinstance(value, datetime.datetime):
        parsed = value
    elif isinstance(value, datetime.date):
        parsed = datetime.datetime.combine(value, datetime.time.min)
    else:
        raise TypeError(f"cannot interpret {value!r} as a date")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


class MediaS3(NpoApiBase):
    """Reads media objects from the S3 bucket for a given environment, bypassing the API."""

    __author__ = "Michiel Meeuwissen"

    def __init__(
        self,
        env: str = "prod",
        access_key: str | None = None,
        secret_access_key: str | None = None,
        region: str | None = None,
        profile: str | None = None,
        max_pool_connections: int = 25,
        debug: bool = False,
        interactive: bool = True,
    ):
        super().__init__(env=env, debug=debug, interactive=interactive)
        self._access_key = access_key
        self._secret_access_key = secret_access_key
        self._region = region
        self._profile = profile
        self._max_pool_connections = max_pool_connections
        self._client = None

    def env(self, e):
        super().env(e)
        env = self.actualenv
        if env not in BUCKETS:
            raise ValueError(f"env must be one of {list(BUCKETS)}, got {env!r}")
        self.bucket = BUCKETS[env]
        self._client = None  # reset so it is recreated on next use
        return self

    def info(self) -> str:
        return f"s3://{self.bucket}"

    def _get_client(self):
        """Create the boto3 S3 client.

        Explicit keys (constructor arguments, S3_ACCESS_KEY / S3_SECRET_ACCESS_KEY from the
        environment or creds.properties) take precedence. Otherwise an AWS profile from
        ~/.aws/credentials is used: the *profile* argument, S3_PROFILE or AWS_PROFILE, or else a
        profile named after the environment (e.g. [prod], [acc]) when it exists. If none of these
        apply, boto's default credential chain ([default]) is used.
        """
        if self._client is None:

            def resolve(arg, key):
                return arg or os.environ.get(key) or self.settings.get(key)

            access_key = resolve(self._access_key, "S3_ACCESS_KEY")
            secret_access_key = resolve(self._secret_access_key, "S3_SECRET_ACCESS_KEY")
            region = resolve(self._region, "S3_REGION")
            config = botocore.client.Config(max_pool_connections=self._max_pool_connections)

            if access_key:
                self.profile_used = None
                session = boto3.session.Session()
                self._client = session.client(
                    "s3",
                    aws_access_key_id=access_key,
                    aws_secret_access_key=secret_access_key,
                    region_name=region,
                    config=config,
                )
            else:
                profile = resolve(self._profile, "S3_PROFILE") or os.environ.get("AWS_PROFILE")
                if profile is None and self.actualenv in boto3.session.Session().available_profiles:
                    profile = self.actualenv
                self.profile_used = profile
                session = boto3.session.Session(profile_name=profile)
                self._client = session.client("s3", region_name=region, config=config)
        return self._client

    def _get_raw(
        self,
        mid: str,
        fmt: str = "json",
        modified_since: DateLike | None = None,
    ) -> str | None:
        key = f"media/{fmt}/{mid}.{fmt}"
        kwargs = {"Bucket": self.bucket, "Key": key}
        since = _as_utc(modified_since)
        if since is not None:
            # GetObject, unlike the listing calls, filters on the timestamp
            # server-side and answers 304 when the object is older.
            kwargs["IfModifiedSince"] = since
        try:
            response = self._get_client().get_object(**kwargs)
            return response["Body"].read().decode("utf-8")
        except ClientError as e:
            if e.response["Error"]["Code"] in ("NoSuchKey", "404", "NotModified", "304"):
                return None
            raise

    def get(
        self,
        mid: str,
        fmt: str = "json",
        modified_since: DateLike | None = None,
    ) -> str | None:
        """Return the raw JSON or XML string for a media object.

        Returns None if the object does not exist, or — when *modified_since*
        is given — if it was not modified after that moment.
        """
        return self._get_raw(mid, fmt, modified_since=modified_since)

    def list_keys(
        self,
        fmt: str = "json",
        modified_since: DateLike | None = None,
        modified_before: DateLike | None = None,
        on_hit: Callable | None = None
    ):
        """Yield (mid, s3_object) for every object under media/<fmt>/.

        The second element is the raw S3 listing entry, so it carries
        LastModified, Size and ETag.

        S3 records LastModified for every object and returns it in the listing,
        but it cannot filter on it: the prefix is always listed in key order,
        never in date order, so *modified_since* (exclusive) and
        *modified_before* (exclusive) are applied here, client-side. The number
        of LIST requests is therefore unaffected by the filter — only the
        objects yielded are.

        :param on_hit: optional ``(mid, obj, yield) -> None`` called for each object that is found.
        """
        since = _as_utc(modified_since)
        before = _as_utc(modified_before)
        prefix = f"media/{fmt}/"
        paginator = self._get_client().get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                mid = obj["Key"].removeprefix(prefix).removesuffix(f".{fmt}")
                if not mid:
                    continue
                last_modified = obj["LastModified"]
                if (since is not None and last_modified <= since) or (
                    before is not None and last_modified >= before
                ):
                    if on_hit is not None:
                        on_hit(mid, obj, False)
                    continue
                if on_hit is not None:
                    on_hit(mid, obj, True)
                yield mid, obj

    def list_mids(
        self,
        fmt: str = "json",
        modified_since: DateLike | None = None,
        modified_before: DateLike | None = None,
        on_hit: Callable | None = None,
    ):
        """Yield all MIDs stored under media/<fmt>/ in the bucket, one page at a time.

        :param on_hit: optional ``(mid, obj, yield) -> None`` called for each object that is found.
        """
        for mid, _obj in self.list_keys(
            fmt=fmt,
            modified_since=modified_since,
            modified_before=modified_before,
            on_hit=on_hit,
        ):
            yield mid

    def list_objects(
        self,
        fmt: str = "json",
        fetch_content: bool = True,
        modified_since: DateLike | None = None,
        modified_before: DateLike | None = None,
        on_hit: Callable | None = None
    ):
        """Yield (mid, content) tuples for all objects under media/<fmt>/.

        When *fetch_content* is True (default) the raw string content of each
        object is fetched and returned as the second element of the tuple.
        When False, the second element is None, making this equivalent to
        iterating keys only (as list_mids does).

        The timestamp filter is applied to the listing entry, before the
        content is fetched, so filtered-out objects cost no GET request.
        """
        for mid, _obj in self.list_keys(fmt=fmt, modified_since=modified_since,
                                        modified_before=modified_before,
                                        on_hit=on_hit):
            yield mid, (self._get_raw(mid, fmt) if fetch_content else None)

    def get_object(
        self,
        mid: str,
        fmt: str = "xml",
        binding=None,
        modified_since: DateLike | None = None,
    ):
        """Return a deserialized media object (xsdata), or None if not found
        (or not modified after *modified_since*)."""
        from npoapi.base import DEFAULT_BINDING

        raw = self._get_raw(mid, fmt, modified_since=modified_since)
        if raw is None:
            return None
        return _deserialize(raw, fmt, binding or DEFAULT_BINDING)


def _deserialize(raw: str, fmt: str, binding):
    from npoapi.base import Binding
    from npoapi.data import MediaUpdateType

    if binding == Binding.XSDATA:
        if fmt == "json":
            from xsdata.formats.dataclass.parsers import JsonParser

            return JsonParser().from_string(raw, MediaUpdateType)
        else:
            from xsdata.formats.dataclass.parsers import XmlParser

            return XmlParser().from_string(raw, MediaUpdateType)
    raise ValueError(f"Unsupported binding: {binding}")
