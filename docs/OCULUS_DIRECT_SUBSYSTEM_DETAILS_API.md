# Oculus direct subsystem details API

This feature is a direct request/response lookup. The Oculus application owns 
QR recognition and sends the saved subsystem name. The NAVIKA backend does not
inspect camera images, recognize QR codes, use fuzzy matching, enqueue a visual
event, or require `/visual/events` polling for this operation.

## Server address

In the wired Quest deployment, call the backend through the existing ADB
reverse connection:

```text
http://127.0.0.1:8030
```

## Accepted names

Fetch the current server-owned list before distributing names to the Oculus
team:

```http
GET /visual/subsystem-names
```

Example response:

```json
{
  "success": true,
  "schema_version": 1,
  "subsystems": [
    {
      "name": "Antenna Array Group (Active Antenna Group)",
      "code": "AAG"
    }
  ]
}
```

The authoritative editable list is
`data/oculus_subsystem_names.json`. Backend maintainers may change a
`request_name` or set `"enabled": false`. Changes apply to the next request;
no Python edit or server restart is required. Names are compared after trimming
outer whitespace and ignoring letter case. They are not matched fuzzily.

The initial accepted names are:

```text
Antenna Array Group (Active Antenna Group)
Auxiliary Drying and Pressurization Group
Central Processing Rack
Digital to Analog Video Converter
Engineering Console
Energy Distribution Rack
Environment Monitoring and Control Unit
Power Adaptation Unit
Process and Control Rack
Turning Control Unit
Uninterrupted Power Supply
```

## Fetch complete details

```http
POST /visual/subsystem-details
Content-Type: application/json
```

Request:

```json
{
  "subsystem_name": "Antenna Array Group (Active Antenna Group)"
}
```

Response shape:

```json
{
  "success": true,
  "requested_name": "Antenna Array Group (Active Antenna Group)",
  "subsystem_code": "AAG",
  "data": {
    "id": "AAG",
    "name": "Antenna Array Group (Active Antenna Group)",
    "description": "...",
    "specifications": [
      {
        "name": "Dimensions",
        "values": [
          { "label": "Length", "value": "4300", "unit": "mm" }
        ]
      }
    ],
    "rawSpecifications": {},
    "maintenanceSchedule": {
      "daily": [],
      "weekly": [],
      "monthly": [],
      "quarterly": [],
      "half_yearly": [],
      "annual": []
    },
    "faults": [],
    "startupProcedure": {},
    "testProcedures": [],
    "images": []
  }
}
```

`specifications` is display-ready and always uses arrays. Values are strings
and `unit` is omitted when the source key has no separate unit.
`rawSpecifications` preserves the canonical JSON without structural changes.
The other sections contain the complete corresponding canonical dataset.
Unity may render any subset.

## Status codes

| Status | Meaning | Client behavior |
|---:|---|---|
| 200 | Complete details returned | Replace the loading view with subsystem content. |
| 404 | Name is unknown or disabled | Show “Subsystem details not available”; do not guess another name. |
| 422 | Missing or whitespace-only `subsystem_name` | Treat as a QR-to-name integration defect. |
| 503 | Server name registry is malformed | Show a retryable configuration error and notify the backend maintainer. |
| Timeout/network error | Backend unavailable | Retain the detected name, show Retry, and resend the same request. |

## Unity request example

Use Newtonsoft JSON because the response contains nested objects whose keys vary
by subsystem. Do not parse the complete response with Unity `JsonUtility`.

```csharp
using System;
using System.Collections;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using UnityEngine;
using UnityEngine.Networking;

[Serializable]
public sealed class SubsystemDetailRequest
{
    public string subsystem_name;
}

public sealed class SubsystemDetailClient : MonoBehaviour
{
    [SerializeField] private string serverBaseUrl = "http://127.0.0.1:8030";
    [SerializeField] private int timeoutSeconds = 10;

    public IEnumerator Fetch(
        string recognizedSubsystemName,
        Action<JObject> onSuccess,
        Action<long, string> onError)
    {
        var body = JsonConvert.SerializeObject(new SubsystemDetailRequest {
            subsystem_name = recognizedSubsystemName
        });
        using var request = new UnityWebRequest(
            serverBaseUrl + "/visual/subsystem-details", "POST");
        request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(body));
        request.downloadHandler = new DownloadHandlerBuffer();
        request.SetRequestHeader("Content-Type", "application/json");
        request.timeout = timeoutSeconds;

        yield return request.SendWebRequest();

        if (request.result != UnityWebRequest.Result.Success) {
            onError?.Invoke(request.responseCode, request.downloadHandler.text);
            yield break;
        }

        try {
            var response = JObject.Parse(request.downloadHandler.text);
            if (response.Value<bool>("success") && response["data"] is JObject data) {
                onSuccess?.Invoke(data);
            } else {
                onError?.Invoke(request.responseCode, "Malformed success response");
            }
        } catch (Exception exception) {
            onError?.Invoke(request.responseCode, exception.Message);
        }
    }
}
```

When a QR name is recognized, show a loading state and run `Fetch`. A Retry
button should call `Fetch` again with the same saved name. This endpoint is
independent of the visual session, cursor, `machine_report`, and Visual Guide
state, so those existing systems must remain unchanged.
