"""Selección reciente de registros de proyecto con evidencia de Madrid."""
import json


def exportar(con, destino):
    docs = {}
    sql = """SELECT c.title, c.folder_id, c.url, d.url, d.sha256, r.code,
        r.description,r.unit,o.price,o.economic_date,r.extractor,r.extractor_version,
        o.confidence, e.fragment, d.id
        FROM price_observations o JOIN contracts c ON c.id=o.contract_id
        JOIN raw_items r ON r.id=o.raw_item_id
        JOIN price_evidence e ON e.observation_id=o.id
        JOIN documents d ON d.id=e.document_id AND d.contract_id=c.id
        WHERE c.source_id='placsp' AND c.province_code='28' AND o.evidence_category='E'
        AND o.price>0 AND o.validation_status='valido' AND o.currency='EUR'
        AND length(d.sha256)=64 AND e.fragment<>'' AND r.unit<>'' AND r.unit<>'%'
        AND o.economic_date IS NOT NULL AND d.url LIKE 'https://%' AND c.url LIKE 'https://%'
        ORDER BY c.published_at DESC,d.id,r.id LIMIT 3000"""
    for row in con.execute(sql):
        docs.setdefault(row[-1], dict(titulo=row[0], expediente=row[1], url=row[2],
                        documento=row[3], sha=row[4], partidas=[]))['partidas'].append(list(row[5:-1]))
    destino.write_text(json.dumps(list(docs.values()), ensure_ascii=False, separators=(',', ':')), encoding='utf8')
