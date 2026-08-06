# REST API

## System Catalog

Base URL: `http://127.0.0.1:8090`

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/setting` | Platform configuration |
| `GET` | `/devices` | All registered devices |
| `GET` | `/devices/{type}` | Devices filtered by type |
| `GET` | `/services` | All registered services |
| `GET` | `/services/{type}` | Services filtered by type |
| `POST` | `/register` | Register a device or service |
| `DELETE` | `/device/{id}` | Remove device |
| `DELETE` | `/service/{id}` | Remove service |

Registration body:

```json
{
  "registerType": "device",
  "id": "rpi_temperature",
  "type": "temperature",
  "topic": "/rehab/patient_001/rpi/temperature",
  "attribute": {
    "unit": "C"
  }
}
```

## ThingSpeak Adapter REST

Base URL: `http://127.0.0.1:8092`

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/latest` | Latest stored record by topic |
| `GET` | `/series?topic={topic}&limit=100` | Stored records for a topic |

## Dashboard Backend

Base URL: `http://127.0.0.1:8093`

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Browser dashboard |
| `GET` | `/api/latest` | Latest stored summaries |
| `GET` | `/api/series?topic={topic}` | Historical series proxy |
