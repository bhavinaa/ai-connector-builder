# GitHub REST API — List repository issues (trimmed excerpt)

Sources (retrieved 2026-12-06):
- https://docs.github.com/en/rest/issues/issues#list-repository-issues
- https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api
- https://docs.github.com/en/rest/authentication/authenticating-to-the-rest-api

Base URL: `https://api.github.com`

## Authentication

Authenticate by sending a token in the `Authorization` header:

```
curl --request GET \
  --url "https://api.github.com/repos/OWNER/REPO/issues" \
  --header "Accept: application/vnd.github+json" \
  --header "Authorization: Bearer YOUR-TOKEN" \
  --header "X-GitHub-Api-Version: 2026-03-10"
```

Public resources can also be read without a token, at a lower rate limit (60 requests per hour).

## List repository issues

`GET /repos/{owner}/{repo}/issues`

List issues in a repository. Only open issues will be listed by default.

Note: GitHub's REST API considers every pull request an issue, but not every issue is a pull
request. For this reason, "Issues" endpoints may return both issues and pull requests in the
response. You can identify pull requests by the `pull_request` key.

### Parameters

| Name | Type | Description |
|------|------|-------------|
| `owner` | string (path) | The account owner of the repository. |
| `repo` | string (path) | The name of the repository. |
| `state` | string | Indicates the state of the issues to return. One of `open`, `closed`, `all`. Default `open`. |
| `sort` | string | What to sort results by: `created`, `updated`, `comments`. Default `created`. |
| `direction` | string | `asc` or `desc`. Default `desc`. |
| `per_page` | integer | The number of results per page (max 100). Default 30. |
| `page` | integer | The page number of the results to fetch. Default 1. |

### Response

Status 200. The body is a JSON **array** of issue objects:

```json
[
  {
    "id": 1,
    "node_id": "MDU6SXNzdWUx",
    "url": "https://api.github.com/repos/octocat/Hello-World/issues/1347",
    "number": 1347,
    "state": "open",
    "title": "Found a bug",
    "body": "I'm having a problem with this.",
    "user": { "login": "octocat", "id": 1 },
    "labels": [],
    "comments": 0,
    "created_at": "2011-04-22T13:33:48Z",
    "updated_at": "2011-04-22T13:33:48Z",
    "closed_at": null
  }
]
```

## Pagination

When a response from the REST API would include many results, GitHub will paginate the results
and return a subset of the results. You can use the `link` header from the response to request
additional pages of data. If an endpoint supports the `per_page` query parameter, you can control
how many results are returned on a page.

When a response is paginated, the response headers will include a `link` header. If the endpoint
does not support pagination, or if all results fit on a single page, the `link` header will be
omitted. The `link` header contains URLs that you can use to fetch additional pages of results:

```
link: <https://api.github.com/repositories/1300192/issues?page=2>; rel="prev",
      <https://api.github.com/repositories/1300192/issues?page=4>; rel="next",
      <https://api.github.com/repositories/1300192/issues?page=515>; rel="last",
      <https://api.github.com/repositories/1300192/issues?page=1>; rel="first"
```

The URL for the next page is followed by `rel="next"`. When you are on the last page, the `link`
header has no `rel="next"` URL.
