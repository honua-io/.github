# Honua

Honua is a cloud-native, AI-ready geospatial platform for teams modernizing GIS infrastructure without a
big-bang rewrite. Its flagship, [honua-server](https://github.com/honua-io/honua-server), connects existing
GIS clients and AI agents to the same PostGIS-backed data through GeoServices REST, OGC APIs, OData,
STAC, tiles, gRPC, and MCP. Supported GeoServices REST desktop and SDK workflows connect without application
rewrites, making migration and coexistence a first-class path. Import existing GeoServices into PostGIS,
migrate GeoServer catalogs, and move supported workflows service by service.

🚀 [Quickstart](https://github.com/honua-io/honua-server#quick-start) · 📖 [Documentation](https://honua.gitbook.io/honuaio/) · ✅ [Proof](https://honua.io/claims.html) · 🌐 [honua.io](https://honua.io)

Honua Server is currently pre-1.0 and under active development.

## Repositories

### Platform

| Repo | What it is |
|---|---|
| [honua-server](https://github.com/honua-io/honua-server) | Flagship multi-protocol geospatial server (FCL-1.0-ALv2) |
| [honua-console](https://github.com/honua-io/honua-console) | Unified web console — Studio, Catalog, Operate, Share |
| [honua-helm](https://github.com/honua-io/honua-helm) | Helm chart — the Kubernetes deploy path |

### SDKs & clients

| Repo | What it is |
|---|---|
| [honua-sdk-js](https://github.com/honua-io/honua-sdk-js) | Typed multi-protocol clients with MapLibre, Cesium, and kepler.gl integrations, GeoServices REST compatibility, and an MCP server |
| [honua-sdk-python](https://github.com/honua-io/honua-sdk-python) | Geoprocessing-focused SDK for GeoPandas and raster workflows, moving existing geoprocessing scripts, and typed data/admin access |
| [honua-sdk-dotnet](https://github.com/honua-io/honua-sdk-dotnet) | DI-ready protocol and admin clients with geometry and offline sync |
| [honua-mobile](https://github.com/honua-io/honua-mobile) | **Experimental:** Reusable .NET MAUI SDK and component foundation for transport, GeoPackage sync, field workflows, maps, and device integration |
| [honua-collect](https://github.com/honua-io/honua-collect) | **Experimental:** End-user offline-first field collection app built on `honua-mobile`, with smart forms, encrypted storage, sync, GPS/media capture, and export |

### Open standards & benchmarks (vendor-neutral)

| Repo | What it is |
|---|---|
| [geospatial-grpc](https://github.com/honua-io/geospatial-grpc) | Open gRPC protocol standard for geospatial services |
| [geospatial-mcp](https://github.com/honua-io/geospatial-mcp) | Open geospatial MCP standard |
| [geobench](https://github.com/honua-io/geobench) | Open benchmark suite for geospatial servers |

### Migration tools

| Tool | What it does |
|---|---|
| [honua-migrate](https://github.com/honua-io/honua-migrate) | Read-only assessment of an existing GIS estate, with a readiness report for planning a move |
| [honua-migrate for JavaScript](https://github.com/honua-io/honua-migrate/tree/trunk/packages/javascript) | Scan existing JavaScript map applications and apply safe Honua/MapLibre codemods |
| [honua-migrate for Python](https://github.com/honua-io/honua-sdk-python/blob/trunk/docs/honua-gp/codemod-translation-coverage.md) | Scan and translate geoprocessing scripts; classify Python and visual-model toolboxes |
| [GeoServices import](https://github.com/honua-io/honua-server/blob/trunk/docs/guides/publish/import-from-geoservices-rest.md) | Discover services on an existing GeoServices REST server or hosted portal, copy features into PostGIS, and publish Honua layers |
| [GeoServer migration](https://github.com/honua-io/honua-server/blob/trunk/docs/guides/migrate/from-geoserver.md) | Scan catalogs, dry-run and apply supported metadata and styles, then repoint WMS/WFS clients |

Licensing varies by repository: `honua-server` and `honua-collect` use the Fair Core License, Version 1.0, ALv2 Future License (FCL-1.0-ALv2);
all other repositories listed here use the Apache License 2.0.

## Security

We welcome security research. See our [Security Policy](https://github.com/honua-io/.github/blob/main/SECURITY.md)
and report vulnerabilities to **security@honua.io**.

Our security posture, standards work, and self-attestations are published on our
[security page](https://honua.io/security.html).
