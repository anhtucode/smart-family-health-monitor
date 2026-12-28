package vn.familyhealth;

import java.time.Clock;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.autoconfigure.security.servlet.UserDetailsServiceAutoConfiguration;
import org.springframework.context.annotation.Bean;

@SpringBootApplication(exclude=UserDetailsServiceAutoConfiguration.class)
public class Application {
    public static void main(String[] args) { SpringApplication.run(Application.class, args); }
    @Bean Clock clock() { return Clock.systemUTC(); }
}
