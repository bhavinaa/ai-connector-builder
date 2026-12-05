# HelpDesk Cases API

Base URL: `http://127.0.0.1:8765`

## Authentication

Every request needs your API key in this header:

```
X-Helpdesk-Key: <your_api_key>
```

Without a valid key the API returns `401` and `{"error": "unauthorized"}`.

## List cases

`GET /helpdesk/api/cases`

Returns support cases, oldest first.

### Query parameters

| Name | Type | Description |
|------|------|-------------|
| `take` | integer | Number of cases to return, 1–100. Default 10. |
| `skip` | integer | Number of cases to skip from the start of the list. Default 0. |

### Pagination

Use offset paging: request `skip=0`, then increase `skip` by `take` for each next page
(`skip=0`, `skip=10`, `skip=20`, ...). A page with fewer than `take` cases is the last page.
Each response also reports `total_cases`, the total number of cases in the list.

### Response

```json
{
  "cases": [
    {
      "case_key": "HD-1A2B3C",
      "headline": "Refund request #1",
      "urgency": 2,
      "opened_at": "2024-01-01T07:12:00Z"
    }
  ],
  "total_cases": 31
}
```

### Case object

| Field | Type | Description |
|-------|------|-------------|
| `case_key` | string | Unique case identifier. |
| `headline` | string | Case subject line. |
| `urgency` | integer | Priority from 1 (low) to 4 (urgent). |
| `opened_at` | string | When the case was opened, ISO 8601 in UTC. |
