CREATE OR REPLACE FUNCTION asset_visible_to(vid uuid, consumer uuid, project text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (
    SELECT 1 FROM asset_versions v JOIN org_assets a ON a.id=v.asset_id
    JOIN current_bot_memberships m ON m.project_id=a.project_id AND m.bot_id=consumer
    LEFT JOIN asset_publications pub ON pub.public_asset_id=a.id
    WHERE v.id=vid AND a.project_id=project AND (pub.id IS NULL OR EXISTS (
        SELECT 1 FROM asset_share_requests req JOIN asset_versions src ON src.id=req.source_version_id
        JOIN org_assets src_asset ON src_asset.id=src.asset_id
        JOIN asset_audience_members producer ON producer.audience_id=pub.audience_id AND producer.bot_id=src_asset.author_bot_id
                                            AND producer.project_id=src_asset.project_id
        JOIN current_bot_memberships active_producer ON active_producer.bot_id=producer.bot_id AND active_producer.project_id=producer.project_id
        JOIN current_owner_projects sf ON sf.project_id=src_asset.project_id
        JOIN current_owner_projects tf ON tf.owner_id=sf.owner_id AND tf.project_id=project
        JOIN asset_audience_members recipient ON recipient.audience_id=pub.audience_id AND recipient.bot_id=consumer
                                              AND recipient.project_id=project
        WHERE req.public_version_id=v.id AND req.status='approved'
        AND (SELECT r.stage FROM asset_reviews r WHERE r.version_id=src.id ORDER BY r.id DESC LIMIT 1) IN ('released','published')
        AND NOT EXISTS (SELECT 1 FROM asset_validation_evidence l JOIN asset_evidence e ON e.id=l.evidence_id
                        WHERE l.version_id=src.id AND e.valid_until<=now())
    )))
$$;
