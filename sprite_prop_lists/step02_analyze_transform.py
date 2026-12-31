import os
import pandas as pd
import sqlite3


def create_sprite_prop_roadmap(params):
    
    # Connect to the SQLite database
    # Note: if the database did not exist, then this
    #       command would create it.
    conn = sqlite3.connect(os.path.join(params['sqlite3_dbs'],'scratchs_neighborhood.db'))
    cursor = conn.cursor()
    
    cursor.executescript('''
        drop table if exists sprite_prop_roadmap;
        
        create temp table sprites_plain as
        select *, 'plain' as sprite_type
        from sprite_costumes_main;
        
        create temp table sprites_landmark as
        select sprite_id,
               prop_id as first_costume,
               prop_id as last_costume,
               concat('landmark - type ', landmark_sprite) as sprite_type
        from landmarks_xwalk;
        
        create temp table sprites as
        select * from sprites_plain
        union all
        select * from sprites_landmark;
        
        create temp table roadmap_root as
        select a.uber_id,
               coalesce(a.sprite_id, b.sprite_id) as sprite_id,
               b.sprite_type,
               b.first_costume,
               b.last_costume,
               c.prop_id,
               c.value as costume_name,
               case when ( a.sprite_id is not null and b.sprite_id is null )
                    then 1 else 0
               end as missing_sprite
        from uber_xwalk a
        full join ( 
            select * 
            from sprites
            where first_costume is not NULL and 
                  last_costume is not NULL
        ) b
        on a.sprite_id = b.sprite_id
        full join (
            select *
            from plain_prop_list
            where keyword like 'costume_name%'
        ) c
        on b.first_costume <= c.prop_id and 
           c.prop_id <= b.last_costume
        order by a.uber_id,
                 a.sprite_id,
                 c.prop_id,
                 c.value;
        
        create table sprite_prop_roadmap as
        select a.uber_id,
               a.sprite_id,
               a.sprite_type,
               a.prop_id,
               a.costume_name,
               case when ( 
                           a.sprite_id is not null 
                           and 
                           (  a.prop_id is null 
                              or 
                              b.num_props < a.last_costume - a.first_costume + 1
                           )
                         )
                         then 'WARNING: Props not defined for the given sprite.'
                    when a.missing_sprite == 1 
                         then 'WARNING: Undefined sprite linked to this uber sprite.'
                    else ''
               end as notes
        from roadmap_root a
        left join (
            /* Even if psrites get repeated multiple times in 
               roadmap_root, each sprite should have the same
               set of distinct propps.  So making this count
               off of roadmap_root should work.
            */
            select sprite_id,
                   count(distinct prop_id) as num_props
            from roadmap_root
            group by sprite_id
        ) b
        on a.sprite_id == b.sprite_id;
    ''')
    
    sprite_prop_roadmap = pd.read_sql_query(
            "select * from sprite_prop_roadmap", conn
    )
    sprite_prop_roadmap.to_parquet(
        os.path.join(params['data_path'],'sprite_prop_roadmap.parquet'), 
        index=False
    )
    status_str = "\nSprite-prop roadmap reproduced."
    return status_str, sprite_prop_roadmap


def compare_dfs(df_comp, df_base, key_vars, diff_var):
    if isinstance(diff_var, list):
        # If diff_var is a list then return error message and 
        # empty df (diff_var needs to be a single variable)
        status_str = f"\nINTERNAL ERROR: Unable to compare.  {diff_var} is not a single variable."
        return pd.DataFrame()
    else:
        status_str = None
        
        # Create list of all relevant variables
        if not isinstance(key_vars, list):
            key_vars = [key_vars]
        all_vars = key_vars
        
        if diff_var not in all_vars:
            all_vars.append(diff_var)
        
        # Deduplicate dfs
        df_comp_ddup = df_comp[all_vars].drop_duplicates()
        df_base_ddup = df_base[all_vars].drop_duplicates()
        
        # Create Compare and Base variable to compare
        df_comp_ddup[f"Compare: {diff_var}"] = df_comp_ddup[diff_var]
        df_base_ddup[f"Base: {diff_var}"] = df_base_ddup[diff_var]
        
        if diff_var not in key_vars:
            df_comp_ddup = df_comp_ddup.drop(columns=[diff_var])
            df_base_ddup = df_base_ddup.drop(columns=[diff_var])
        
        # Merge df_comp to df_base by key_vars
        # Drop original diff_var
        df_diff_pre = pd.merge(
            df_comp_ddup, df_base_ddup,
            on = key_vars,
            how = "outer"
        ).drop(columns=[diff_var])
        
        # Keep only differences
        df_diff = df_diff_pre[
            ( 
                (df_diff_pre[f"Compare: {diff_var}"].isna()) 
                &
                (~df_diff_pre[f"Base: {diff_var}"].isna()) 
            ) |
            ( 
                (~df_diff_pre[f"Compare: {diff_var}"].isna()) 
                &
                (df_diff_pre[f"Base: {diff_var}"].isna()) 
            ) |
            ( 
                (~df_diff_pre[f"Compare: {diff_var}"].isna()) 
                &
                (~df_diff_pre[f"Base: {diff_var}"].isna()) 
                &
                (df_diff_pre[f"Compare: {diff_var}"] != df_diff_pre[f"Base: {diff_var}"])
            )
        ]
    
    # Return table of differences
    return status_str, df_diff


def all_comps(
    base_uber_sprite_list, 
    base_plain_sprite_list, 
    base_plain_prop_list,
    comp_uber_sprite_list, 
    comp_plain_sprite_list, 
    comp_plain_prop_list
):
    #Compare uber sprite indices
    if not comp_uber_sprite_list.empty and not base_uber_sprite_list.empty:
        status_str, uber_id_diff = compare_dfs(
            comp_uber_sprite_list, 
            base_uber_sprite_list, 
            key_vars = 'uber_id', 
            diff_var = 'uber_id'
        )
    else:
        status_str = "WARNING: Empty base or comparison uber sprite list -- unable to generate comparison on uber_id."
        uber_id_diff = pd.DataFrame()
    
    # Return status string and all diff tables
    return (
        status_str, 
        uber_id_diff
    )


