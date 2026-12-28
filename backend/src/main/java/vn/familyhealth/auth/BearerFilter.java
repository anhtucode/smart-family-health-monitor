package vn.familyhealth.auth;

import java.io.IOException;
import java.util.List;
import jakarta.servlet.*;
import jakarta.servlet.http.*;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

@Component
public class BearerFilter extends OncePerRequestFilter {
    private final AuthService auth;
    public BearerFilter(AuthService auth) { this.auth=auth; }
    @Override protected void doFilterInternal(HttpServletRequest request,HttpServletResponse response,FilterChain chain) throws ServletException,IOException {
        String header=request.getHeader("Authorization");
        if(header!=null && header.regionMatches(true,0,"Bearer ",0,7)) {
            auth.authenticate(header.substring(7)).ifPresent(actor->SecurityContextHolder.getContext()
                .setAuthentication(new UsernamePasswordAuthenticationToken(actor,null,List.of())));
        }
        chain.doFilter(request,response);
    }
}
