{% macro record_hash(relation_alias) %}

    {{ return(
        adapter.dispatch('record_hash', 'ecommerce')(
            relation_alias
        )
    ) }}

{% endmacro %}


{% macro postgres__record_hash(relation_alias) %}

    md5(
        to_jsonb({{ relation_alias }})::text
    )

{% endmacro %}


{% macro databricks__record_hash(relation_alias) %}

    md5(
        to_json(
            struct({{ relation_alias }}.*),
            map('ignoreNullFields', 'false')
        )
    )

{% endmacro %}
