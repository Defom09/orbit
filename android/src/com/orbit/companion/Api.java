package com.orbit.companion;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.security.KeyStore;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONObject;

final class Api {
    private final Context context;
    volatile String origin;
    private volatile String cookie = "";
    Api(Context context) {
        this.context = context;
        origin = context.getSharedPreferences("orbit", 0).getString("origin", "");
        try { cookie = decrypt(context.getSharedPreferences("orbit",0).getString("session", "")); }
        catch (Exception ignored) { clear(); }
    }
    void configure(String address) throws Exception {
        URI u = new URI(address.trim());
        if (!"https".equals(u.getScheme()) || u.getHost() == null || !u.getHost().endsWith(".ts.net") ||
                u.getUserInfo()!=null || u.getQuery()!=null || u.getFragment()!=null ||
                (u.getPort()!=-1 && u.getPort()!=443) || !(u.getPath().isEmpty() || u.getPath().equals("/")))
            throw new IOException("Enter your private https://…ts.net address.");
        String next = "https://" + u.getHost();
        if (!next.equals(origin)) clear();
        origin = next;
        context.getSharedPreferences("orbit",0).edit().putString("origin",origin).apply();
    }
    synchronized void clear() {
        cookie = "";
        context.getSharedPreferences("orbit",0).edit().remove("session").apply();
    }
    JSONObject json(String path, JSONObject body) throws Exception {
        return new JSONObject(new String(request(path, body==null?null:body.toString().getBytes("UTF-8"), "application/json"),"UTF-8"));
    }
    byte[] request(String path, byte[] body, String type) throws Exception {
        HttpURLConnection c = (HttpURLConnection)new URL(origin+path).openConnection();
        c.setInstanceFollowRedirects(false);
        c.setConnectTimeout(8000); c.setReadTimeout(15000);
        c.setRequestProperty("Origin", origin);
        String session = cookie;
        if (!session.isEmpty()) c.setRequestProperty("Cookie",session);
        try {
            if (body!=null) {
                c.setRequestMethod("POST"); c.setDoOutput(true);
                c.setRequestProperty("Content-Type",type); c.setFixedLengthStreamingMode(body.length);
                try(OutputStream out=c.getOutputStream()){out.write(body);}
            }
            int status = c.getResponseCode();
            InputStream source = status>=400?c.getErrorStream():c.getInputStream();
            byte[] result = read(source, 26*1024*1024);
            if (status==401) clear();
            if (status<200 || status>=300) {
                String message="Connection failed ("+status+"). Check Tailscale and the PC companion.";
                try {message = new JSONObject(new String(result,"UTF-8")).optString("error", message);} catch(Exception ignored){}
                throw new IOException(message);
            }
            String incoming=c.getHeaderField("Set-Cookie");
            if(incoming!=null && incoming.startsWith("orbit=")) {
                String next=incoming.split(";",2)[0];
                if(next.equals("orbit=")) clear();
                else synchronized(this) {
                    cookie=next;
                    context.getSharedPreferences("orbit",0).edit().putString("session",encrypt(next)).apply();
                }
            }
            return result;
        } finally { c.disconnect(); }
    }
    static byte[] read(InputStream in,int limit) throws IOException {
        if(in==null)return new byte[0];
        try(InputStream source=in;ByteArrayOutputStream out=new ByteArrayOutputStream()) {
            byte[] block=new byte[16384]; int n;
            while((n=source.read(block))!=-1){if(out.size()+n>limit)throw new IOException("File is too large (25 MB maximum).");out.write(block,0,n);}
            return out.toByteArray();
        }
    }
    private javax.crypto.SecretKey key() throws Exception {
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");store.load(null);
        if(!store.containsAlias("orbit-session")) {
            KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
            gen.init(new KeyGenParameterSpec.Builder("orbit-session",KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            gen.generateKey();
        }
        return (javax.crypto.SecretKey)store.getKey("orbit-session",null);
    }
    private String encrypt(String value)throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");c.init(Cipher.ENCRYPT_MODE,key());
        return Base64.encodeToString(c.getIV(),Base64.NO_WRAP)+":"+Base64.encodeToString(c.doFinal(value.getBytes("UTF-8")),Base64.NO_WRAP);
    }
    private String decrypt(String value)throws Exception {
        if(value.isEmpty())return "";
        String[] parts=value.split(":"); Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));
        return new String(c.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)),"UTF-8");
    }
}
