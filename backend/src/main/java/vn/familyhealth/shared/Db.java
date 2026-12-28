package vn.familyhealth.shared;

import java.util.*;
import java.sql.Timestamp;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class Db {
    private final NamedParameterJdbcTemplate jdbc;
    public Db(NamedParameterJdbcTemplate jdbc) { this.jdbc=jdbc; }
    public static Map<String,Object> params(Object... entries) {
        var map=new LinkedHashMap<String,Object>();
        for(int i=0;i<entries.length;i+=2) map.put((String)entries[i],entries[i+1]);
        return map;
    }
    public int update(String sql,Map<String,?> args) { return jdbc.update(sql,args); }
    public List<Map<String,Object>> rows(String sql,Map<String,?> args) {
        return jdbc.query(sql,args,(rs,n)-> {
            var row=new LinkedHashMap<String,Object>();var meta=rs.getMetaData();
            for(int i=1;i<=meta.getColumnCount();i++) {
                Object value=rs.getObject(i);
                if(value instanceof Timestamp timestamp) value=timestamp.toInstant();
                row.put(meta.getColumnLabel(i).toLowerCase(Locale.ROOT),value);
            }
            return row;
        });
    }
    public Optional<Map<String,Object>> one(String sql,Map<String,?> args) { return rows(sql,args).stream().findFirst(); }
    public Map<String,Object> required(String sql,Map<String,?> args) { return one(sql,args).orElseThrow(ApiException::missing); }
    public boolean exists(String sql,Map<String,?> args) { return !rows(sql,args).isEmpty(); }
    public long count(String sql,Map<String,?> args) { return jdbc.queryForObject(sql,args,Long.class); }
    public static UUID uuid(Map<String,Object> row,String key) { return UUID.fromString(row.get(key).toString()); }
}
